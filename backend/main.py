"""
XB Special Projects Truck Booking Centralised Operation Request Database
"""

import os
import re
import csv
import io
import json
import uuid
import math
import hashlib
import hmac
import contextvars
from urllib.parse import quote
import base64
import secrets
import time
import threading
from datetime import datetime, timezone, date, timedelta
from urllib.parse import urlparse, unquote
from typing import Optional
from decimal import Decimal

from fastapi import FastAPI, HTTPException, UploadFile, File, Form, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, FileResponse, Response
from fastapi.middleware.cors import CORSMiddleware
from starlette.concurrency import run_in_threadpool

import pymysql

import storage as obj_storage

APP_NAME = "XB Special Projects Truck Booking Centralised Operations"

app = FastAPI(title=APP_NAME, docs_url="/api/docs")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

import traceback as _traceback

@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    _traceback.print_exc()
    return JSONResponse(status_code=500, content={"detail": f"Internal server error: {type(exc).__name__}: {exc}"})

# ---------------------------------------------------------------------------
# Database
# ---------------------------------------------------------------------------

def get_database_url():
    url = os.environ.get("DATABASE_URL")
    if not url:
        return None
    parsed = urlparse(url)
    username = unquote(parsed.username) if parsed.username else ""
    password = unquote(parsed.password) if parsed.password else ""
    return {
        "host": parsed.hostname or "localhost",
        "port": parsed.port or 3306,
        "user": username,
        "password": password,
        "database": parsed.path.lstrip("/") or "",
        "charset": "utf8mb4",
        "cursorclass": pymysql.cursors.DictCursor,
    }

DB_CONFIG = get_database_url()
LOCAL_MODE = DB_CONFIG is None

if LOCAL_MODE:
    print("[LOCAL MODE] No DATABASE_URL found - data not saved between restarts")
else:
    print(f"[DATABASE] Connected: {DB_CONFIG['host']}:{DB_CONFIG['port']}/{DB_CONFIG['database']}")

def get_db():
    if LOCAL_MODE:
        return None
    try:
        return pymysql.connect(**DB_CONFIG, connect_timeout=10)
    except Exception as e:
        print(f"[DB ERROR] {e}")
        return None

# ---------------------------------------------------------------------------
# Local in-memory store
# ---------------------------------------------------------------------------

_store = {
    "users": [{"id": 1, "email": "nigel.ng@ninjavan.co", "name": "Nigel Ng", "role": "master_admin", "is_active": True, "created_at": "2026-01-01 00:00:00", "updated_at": "2026-01-01 00:00:00"}],
    "ports": [
        {"id": 1, "name": "Manila Port", "code": "MNL", "location": "Manila, Philippines", "city": "Manila", "latitude": 14.5995, "longitude": 120.9842, "is_active": True, "created_at": "2026-01-01"},
        {"id": 2, "name": "Cebu Port", "code": "CEB", "location": "Cebu City, Philippines", "city": "Cebu City", "latitude": 10.3157, "longitude": 123.8854, "is_active": True, "created_at": "2026-01-01"},
        {"id": 3, "name": "Davao Port", "code": "DVO", "location": "Davao City, Philippines", "city": "Davao City", "latitude": 7.1907, "longitude": 125.4553, "is_active": True, "created_at": "2026-01-01"},
    ],
    "accounts": [
        {"id": 1, "name": "Ninja Van PH", "code": "NVPH", "is_active": True, "created_at": "2026-01-01"},
    ],
    "departments": [
        {"id": 1, "name": "PHCC", "code": "PHCC", "is_active": True, "created_at": "2026-01-01"},
        {"id": 2, "name": "PDFF", "code": "PDFF", "is_active": True, "created_at": "2026-01-01"},
        {"id": 3, "name": "PDFF Provincial", "code": "PDFF Provincial", "is_active": True, "created_at": "2026-01-01"},
        {"id": 4, "name": "3PL XDOC", "code": "3PL XDOC", "is_active": True, "created_at": "2026-01-01"},
    ],
    "packaging_types": [
        {"id": 1, "name": "Pallet", "code": "PLT", "is_active": True, "created_at": "2026-01-01"},
        {"id": 2, "name": "Box", "code": "BOX", "is_active": True, "created_at": "2026-01-01"},
        {"id": 3, "name": "Carton", "code": "CTN", "is_active": True, "created_at": "2026-01-01"},
    ],
    "truck_statuses": [
        {"id": 1, "name": "Pending", "code": "pending", "color": "#F59E0B", "is_active": True},
        {"id": 2, "name": "Allocated", "code": "allocated", "color": "#3B82F6", "is_active": True},
        {"id": 3, "name": "In Transit", "code": "in_transit", "color": "#8B5CF6", "is_active": True},
        {"id": 4, "name": "Delivered", "code": "delivered", "color": "#10B981", "is_active": True},
        {"id": 5, "name": "Cancelled", "code": "cancelled", "color": "#EF4444", "is_active": True},
        {"id": 6, "name": "On Hold", "code": "on_hold", "color": "#6B7280", "is_active": True},
        {"id": 7, "name": "Foul Trip", "code": "foul_trip", "color": "#DC2626", "is_active": True},
    ],
    "truck_types": [
        {"id": 1, "name": "6W Truck", "code": "6W", "max_capacity_kg": 5000, "max_capacity_cbm": 20, "max_capacity_units": 20, "is_active": True, "created_at": "2026-01-01"},
        {"id": 2, "name": "10W Truck", "code": "10W", "max_capacity_kg": 10000, "max_capacity_cbm": 40, "max_capacity_units": 40, "is_active": True, "created_at": "2026-01-01"},
        {"id": 3, "name": "Container 20ft", "code": "C20", "max_capacity_kg": 20000, "max_capacity_cbm": 33, "max_capacity_units": None, "is_active": True, "created_at": "2026-01-01"},
    ],
    "truck_type_capacities": [
        {"id": 1, "truck_type_id": 1, "packaging_type_id": 1, "max_quantity": 20, "created_at": "2026-01-01"},
        {"id": 2, "truck_type_id": 1, "packaging_type_id": 2, "max_quantity": 100, "created_at": "2026-01-01"},
        {"id": 3, "truck_type_id": 1, "packaging_type_id": 3, "max_quantity": 80, "created_at": "2026-01-01"},
        {"id": 4, "truck_type_id": 2, "packaging_type_id": 1, "max_quantity": 40, "created_at": "2026-01-01"},
        {"id": 5, "truck_type_id": 2, "packaging_type_id": 2, "max_quantity": 200, "created_at": "2026-01-01"},
        {"id": 6, "truck_type_id": 2, "packaging_type_id": 3, "max_quantity": 160, "created_at": "2026-01-01"},
    ],
    "trucks": [
        {"id": 1, "plate_number": "ABC1234", "truck_type_id": 1, "vendor_id": 1, "driver_name": "Juan Dela Cruz", "driver_phone": "+639171234567", "helper_name": "Pedro Santos", "status": "available", "is_active": True, "is_available": True, "created_at": "2026-01-15 08:00:00"},
        {"id": 2, "plate_number": "XYZ5678", "truck_type_id": 1, "vendor_id": 1, "driver_name": "Jose Reyes", "driver_phone": "+639181234567", "helper_name": "", "status": "available", "is_active": True, "is_available": True, "created_at": "2026-02-20 08:00:00"},
        {"id": 3, "plate_number": "DEF9012", "truck_type_id": 2, "vendor_id": 2, "driver_name": "Miguel Santos", "driver_phone": "+639191234567", "helper_name": "Luis Garcia", "status": "available", "is_active": True, "is_available": True, "created_at": "2026-03-10 08:00:00"},
        {"id": 4, "plate_number": "GHI3456", "truck_type_id": 3, "vendor_id": 2, "driver_name": "Carlos Reyes", "driver_phone": "+639201234567", "helper_name": "", "status": "available", "is_active": True, "is_available": True, "created_at": "2026-04-05 08:00:00"},
    ],
    "truck_requests": [], "attachments": [], "manifests": [], "vendor_rates": [],
    "driver_accounts": [], "driver_sessions": {}, "scan_pickup": [], "scan_unload": [],
    "vendor_evaluations": [], "pending_allocations": [], "vendors": [
        {"id": 1, "name": "ABC Logistics", "contact_person": "Pedro Santos", "phone": "+639171111111", "email": "pedro@abc.com", "address": "Manila", "is_active": True, "created_at": "2026-01-01 08:00:00"},
        {"id": 2, "name": "XYZ Transport", "contact_person": "Luis Garcia", "phone": "+639172222222", "email": "luis@xyz.com", "address": "Cebu", "is_active": True, "created_at": "2026-01-01 08:00:00"},
    ],
    "truck_request_history": [],
    "capacity_conversion": {"base_packaging_type_id": 1, "factors": {"1": 1.0, "2": 1.0, "3": 1.0}},
    "role_visibility": {
        "viewer": ["dashboard", "masterlist", "user-guide"],
        "normal_user": ["dashboard", "new-request", "masterlist", "pending", "user-guide"],
        "admin": ["dashboard", "new-request", "masterlist", "pending", "fleet", "rates", "evaluation", "cost", "foul-trip-review", "trip-utilisation", "library", "users", "vendor-trucks", "user-guide"],
        "master_admin": ["dashboard", "new-request", "masterlist", "pending", "fleet", "rates", "evaluation", "cost", "foul-trip-review", "trip-utilisation", "library", "users", "role-visibility", "vendor-trucks", "user-guide"]
    },
    "_cnt": {"users": 1, "ports": 3, "accounts": 1, "departments": 4, "packaging_types": 3,
             "truck_statuses": 7, "truck_types": 3, "truck_type_capacities": 6, "trucks": 4,
             "truck_requests": 0, "attachments": 0, "manifests": 0, "vendor_rates": 0,
              "vendor_evaluations": 0, "pending_allocations": 0, "vendors": 2, "truck_request_history": 0,
              "driver_accounts": 0, "scan_pickup": 0, "scan_unload": 0},
    "_seq": {},
    "_upload": os.path.join(os.path.dirname(os.path.abspath(__file__)), "uploads"),
}
os.makedirs(_store["_upload"], exist_ok=True)

# One-time cleanup: legacy Allocated rows that already carry a truck plate and
# vendor were really already on the road -- promote them to In Transit.
if LOCAL_MODE:
    for _r in _store["truck_requests"]:
        if _r.get("status_id") == 2 and _r.get("assigned_truck_id"):
            _tk = next((t for t in _store["trucks"] if t["id"] == _r.get("assigned_truck_id")), None)
            if _tk and _tk.get("plate_number") and (_tk.get("vendor_id") or _r.get("vendor_id")):
                _r["status_id"] = 3

def nid(t):
    _store["_cnt"][t] = _store["_cnt"].get(t, 0) + 1
    return _store["_cnt"][t]

_GMT8 = timezone(timedelta(hours=8))

def nows():
    """Current time as 'YYYY-MM-DD HH:MM:SS' in GMT+8.

    Every timestamp the app writes (and every NOW()/ON UPDATE the database
    session writes, which also runs in +08:00) lands in GMT+8, so the stored
    value is displayed as-is.
    """
    return datetime.now(_GMT8).strftime("%Y-%m-%d %H:%M:%S")

def to_gmt8(v):
    """Stored timestamp -> 'YYYY-MM-DD HH:MM:SS'.

    Storage is already GMT+8, so this only normalises format (ISO 'T'/'Z' and
    fractional seconds) and never shifts the value.
    """
    if not v:
        return v
    if isinstance(v, datetime):
        return v.strftime("%Y-%m-%d %H:%M:%S")
    s = str(v).strip().replace("T", " ").replace("Z", "")
    for fmt, n in (("%Y-%m-%d %H:%M:%S", 19), ("%Y-%m-%d %H:%M", 16), ("%Y-%m-%d", 10)):
        try:
            return datetime.strptime(s[:n], fmt).strftime("%Y-%m-%d %H:%M:%S")
        except ValueError:
            continue
    return v

def parse_dt(dt_str):
    if not dt_str: return None
    try: return datetime.fromisoformat(str(dt_str).replace('Z', '+00:00'))
    except: return None

def validate_delivered_chronology(body):
    fields = [
        ("arrived_pickup_datetime", "Arrived Pickup"),
        ("start_loading_datetime", "Start Loading"),
        ("end_loading_datetime", "End Loading"),
        ("arrived_dest_datetime", "Arrived Destination"),
        ("start_unloading_datetime", "Start Unloading"),
        ("end_unloading_datetime", "End Unloading"),
    ]
    prev = None
    for fld, label in fields:
        val = body.get(fld)
        if not val: raise HTTPException(400, f"{label} is required for Delivered status")
        dt = parse_dt(val)
        if not dt: raise HTTPException(400, f"Invalid {label} datetime format")
        if prev and dt < prev[1]:
            raise HTTPException(400, f"{label} ({dt.strftime('%Y-%m-%d %H:%M')}) cannot be earlier than {prev[0]} ({prev[1].strftime('%Y-%m-%d %H:%M')})")
        prev = (label, dt)

def _rate_drops(rate_match):
    drops = (rate_match or {}).get("destination_drops") or []
    if isinstance(drops, str):
        try: drops = json.loads(drops)
        except Exception: drops = []
    return drops if isinstance(drops, list) else []

def _is_first_drop(drop_sequence):
    try:
        return drop_sequence in (None, "") or int(drop_sequence) <= 1
    except (TypeError, ValueError):
        return True

# --- Rate Card Management: rates by origin CITY -> destination CITY ------------------------
# A trip is priced on ONE rate card: the vendor / truck type / origin city of the trip and the
# destination city of drop 1, valid on the trip's price date (trip_price_date). Rate/Trip is
# charged once (drop 1); every further destination PORT of the trip - in the same city or not -
# adds the card's Additional drop rate (stored in default_rate); a request going to a port the
# trip already visits adds nothing.

def city_norm(c):
    return re.sub(r"\s+", " ", str(c or "")).strip().lower()

_PORT_CITY = {"at": 0.0, "map": {}}

def _port_city_map(force=False):
    now = time.time()
    if force or now - _PORT_CITY["at"] > 10:
        rows = _store["ports"] if LOCAL_MODE else db_q("SELECT id, name, city FROM ports")
        _PORT_CITY["map"] = {r["id"]: (str(r.get("city") or "").strip() or str(r.get("name") or "").strip())
                             for r in rows}
        _PORT_CITY["at"] = now
    return _PORT_CITY["map"]

def port_city(port_id):
    """The city of a port for rate cards: its City, else (no city set) the port's own name."""
    if not port_id:
        return ""
    m = _port_city_map()
    if port_id not in m:
        m = _port_city_map(force=True)
    return m.get(port_id, "")

def card_origin_city(card):
    return str((card or {}).get("origin_city") or "").strip() or port_city((card or {}).get("origin_port_id"))

def card_dest_city(card):
    return str((card or {}).get("destination_city") or "").strip() or port_city((card or {}).get("destination_port_id"))

def compute_rate(rate_match, dest_port_id, drop_sequence=None):
    """Price of one request on a given rate card (see rate_basis)."""
    return rate_basis(rate_match, dest_port_id, drop_sequence)[0]

def rate_basis(rate_match, dest_port_id=None, drop_sequence=None):
    """(amount, basis) of a request on a card without trip context: drop 1 -> Rate/Trip,
    a later drop -> Additional drop rate (price_request also knows the ports already visited)."""
    if not rate_match: return 0, ""
    if _is_first_drop(drop_sequence):
        return float(rate_match.get("rate_per_trip", 0) or 0), "Rate/Trip"
    return float(rate_match.get("default_rate", 0) or 0), "Additional drop"

def pick_rate(cards, dest_port_id, primary_dest=None, drop_sequence=None):
    """cards are the trip's in-range cards for its vendor / truck type / origin city /
    drop-1 destination city, latest-starting first: the first one prices it (rate_basis)."""
    cards = [c for c in (cards or []) if c]
    if not cards:
        return None, 0, ""
    amt, basis = rate_basis(cards[0], dest_port_id, drop_sequence)
    return cards[0], amt, basis

# Status transition rules:
# Pending(1)/Allocated(2) -> can go to: Allocated(2), In Transit(3), Delivered(4), Cancelled(5), On Hold(6), Foul Trip(7)
# In Transit(3) -> can go to: On Hold(6), Foul Trip(7), Delivered(4), Cancelled(5) (NOT Pending, NOT Allocated)
# Foul Trip(7) -> can go to: On Hold(6), Foul Trip(7) (NOT Pending, NOT Allocated)
# Delivered(4)/Cancelled(5) -> can go to: On Hold(6) (NOT Pending, NOT Allocated)
# On Hold(6) -> can go to: In Transit(3), Delivered(4), Cancelled(5), Foul Trip(7) (NOT Pending, NOT Allocated)
VALID_STATUS_TRANSITIONS = {
    1: [2, 3, 4, 5, 6, 7],    # Pending -> Allocated, In Transit, Delivered, Cancelled, On Hold, Foul Trip
    2: [1, 3, 4, 5, 6, 7],    # Allocated -> Pending, In Transit, Delivered, Cancelled, On Hold, Foul Trip
    3: [4, 5, 6, 7],          # In Transit -> Delivered, Cancelled, On Hold, Foul Trip
    4: [6],                    # Delivered -> On Hold
    5: [6],                    # Cancelled -> On Hold
    6: [3, 4, 5, 7],          # On Hold -> In Transit, Delivered, Cancelled, Foul Trip
    7: [6, 7],                 # Foul Trip -> On Hold, Foul Trip
}

def validate_status_transition(old_status_id, new_status_id):
    if old_status_id == new_status_id: return
    allowed = VALID_STATUS_TRANSITIONS.get(old_status_id, [])
    if new_status_id not in allowed:
        status_names = {1: "Pending", 2: "Allocated", 3: "In Transit", 4: "Delivered", 5: "Cancelled", 6: "On Hold", 7: "Foul Trip"}
        raise HTTPException(400, f"Cannot change status from {status_names.get(old_status_id, '?')} to {status_names.get(new_status_id, '?')}")

def _trip_letter(seq):
    if not seq or seq < 1:
        return "A"
    if seq <= 26:
        return chr(64 + seq)
    return "A"

def trip_stop_letters(rows):
    """Trip letter of each request, by stop: drops next to each other (in drop order) that go
    to the same destination port are one stop in the scanning app and share one letter.
    3 requests, the first two to the same port -> A, A, B. Returns {request id: letter}."""
    out, n, prev = {}, 0, object()
    for r in sorted(rows, key=lambda x: (x.get("drop_sequence") is None, x.get("drop_sequence") or 0, x.get("id") or 0)):
        dest = r.get("destination_port_id")
        if not (dest and dest == prev):
            n += 1
        prev = dest
        out[r.get("id")] = _trip_letter(n)
    return out

def reletter_trip(base):
    """Give a trip's requests their stop letters (see trip_stop_letters) - open or finished
    trips alike. Returns how many requests changed."""
    if not base or str(base).startswith("req-"):
        return 0
    if LOCAL_MODE:
        rows = [r for r in _store["truck_requests"] if r.get("trip_id") and trip_base(r["trip_id"]) == base
                and r.get("drop_sequence") is not None and r.get("status_id") != 1]
    else:
        rows = [r for r in db_q("""SELECT id, trip_id, drop_sequence, destination_port_id, status_id FROM truck_requests
                WHERE status_id<>1 AND drop_sequence IS NOT NULL AND (trip_id=%s OR trip_id LIKE %s)""", (base, base + "-_"))
                if trip_base(r.get("trip_id")) == base]
    if not rows:
        return 0
    # Cancelled / Foul Trip requests are not on the route any more: they keep their ID and
    # do not split or join stops.
    rows = [r for r in rows if r.get("status_id") not in (5, 7)]
    letters = trip_stop_letters(rows)
    changed = 0
    for r in rows:
        want = f"{base}-{letters[r['id']]}"
        if r.get("trip_id") == want:
            continue
        changed += 1
        _set_trip_id_everywhere(r, want)
    return changed

def _set_trip_id_everywhere(r, want):
    """New trip ID on the request and on its copies in the truck history archive."""
    if LOCAL_MODE:
        r["trip_id"] = want
        for h in _store.get("truck_request_history", []):
            if h.get("truck_request_id") == r["id"]:
                h["trip_id"] = want
        return
    db_x("UPDATE truck_requests SET trip_id=%s WHERE id=%s", (want, r["id"]))
    db_x("UPDATE truck_request_history SET trip_id=%s WHERE truck_request_id=%s", (want, r["id"]))

def trip_base(tid):
    """Shared base of a trip id ('ABC-00001-A' -> 'ABC-00001'); groups a batch."""
    if not tid:
        return None
    tid = str(tid)
    if tid.startswith("req-"):
        return tid
    head, sep, tail = tid.rpartition("-")
    if sep and len(tail) == 1 and tail.isalpha():
        return head
    return tid

def _advance_seq_state(state, width0=7, value0=1):
    if not state:
        state["width"] = width0
        state["value"] = value0
    s = str(state["value"]).zfill(state["width"])
    if state["value"] >= 10 ** state["width"] - 1:
        state["width"] += 1
        state["value"] = 1
    else:
        state["value"] += 1
    return s

def next_seq_string(key, width0=7, value0=1):
    """Allocate the next zero-padded running sequence for key.

    Starts at width0 digits (e.g. 00001 or 001). When a key reaches all 9s
    for its current width (99999 / 999), the next allocation uses the next
    wider zero-padded field — strings stay unique as the field grows.
    """
    if LOCAL_MODE:
        st = _store["_seq"].setdefault(key, {"width": width0, "value": value0})
        return _advance_seq_state(st, width0, value0)
    db = get_db()
    if not db:
        raise HTTPException(500, "Database unavailable for sequence")
    try:
        with db.cursor() as c:
            for _ in range(8):
                c.execute("SELECT width, next_value FROM id_sequences WHERE seq_key=%s FOR UPDATE", (key,))
                row = c.fetchone()
                if row is None:
                    try:
                        c.execute(
                            "INSERT INTO id_sequences (seq_key, width, next_value) VALUES (%s, %s, %s)",
                            (key, width0, value0 + 1))
                        db.commit()
                        return str(value0).zfill(width0)
                    except Exception:
                        db.rollback()
                        continue
                width = int(row["width"])
                val = int(row["next_value"])
                s = str(val).zfill(width)
                if val >= 10 ** width - 1:
                    c.execute("UPDATE id_sequences SET width=%s, next_value=1 WHERE seq_key=%s",
                              (width + 1, key))
                else:
                    c.execute("UPDATE id_sequences SET next_value=%s WHERE seq_key=%s",
                              (val + 1, key))
                db.commit()
                return s
            raise HTTPException(500, "Could not allocate sequence number")
    finally:
        db.close()

def _prefix_from_name(name):
    name = (name or "").strip()
    first = ""
    for ch in name:
        if ch.isalnum(): first += ch
        elif first: break
    return first.upper() or "SPT"

def trip_prefix_for(truck_id):
    vendor = None
    if truck_id:
        if LOCAL_MODE:
            truck = next((t for t in _store["trucks"] if t["id"] == truck_id), None)
            if truck:
                vendor = next((v for v in _store["vendors"] if v["id"] == truck.get("vendor_id")), None)
        else:
            vendor = db_1("SELECT v.name as name FROM trucks t LEFT JOIN vendors v ON t.vendor_id=v.id WHERE t.id=%s", (truck_id,))
    return _prefix_from_name((vendor or {}).get("name"))

def trip_prefix_for_vendor(vendor_id):
    if not vendor_id:
        return "SPT"
    if LOCAL_MODE:
        vendor = next((v for v in _store["vendors"] if v["id"] == vendor_id), None)
    else:
        vendor = db_1("SELECT name FROM vendors WHERE id=%s", (vendor_id,))
    return _prefix_from_name((vendor or {}).get("name"))

def next_trip_base(truck_id=None):
    return f"{trip_prefix_for(truck_id)}-{next_seq_string('trip', width0=5)}"

def compute_trip_id(reqs_on_truck, request_id):
    target = next((r for r in reqs_on_truck if r.get("id") == request_id), None)
    if not target:
        return None
    if target.get("trip_id"):
        return target["trip_id"]
    if target.get("drop_sequence") is None or not target.get("assigned_truck_id"):
        return None
    status = target.get("status_id")
    if status in (2, 3):
        allocated = [r for r in reqs_on_truck
                     if r.get("status_id") in (2, 3) and r.get("drop_sequence") is not None]
        if not any(r.get("id") == request_id for r in allocated):
            allocated = [target]
        sibling = next((r for r in allocated if r.get("trip_id")), None)
        if sibling:
            base = sibling["trip_id"].rsplit("-", 1)[0]
            return f"{base}-{_trip_letter(target.get('drop_sequence'))}"
    else:
        # Terminal: inherit only from another terminal on the same truck
        # (same past generation). Never from current actives — truck may
        # have been reused for a later, unrelated trip.
        sibling = next((r for r in reqs_on_truck
                        if r.get("status_id") in (4, 5, 7) and r.get("trip_id")
                        and r.get("drop_sequence") is not None
                        and r.get("id") != request_id), None)
        if sibling:
            base = sibling["trip_id"].rsplit("-", 1)[0]
            return f"{base}-{_trip_letter(target.get('drop_sequence'))}"
        allocated = [target]
    base = next_trip_base(target.get("assigned_truck_id"))
    return f"{base}-{_trip_letter(target.get('drop_sequence'))}"

def resolve_trip_id(row, truck_reqs=None):
    if row is None:
        return None
    if row.get("trip_id"):
        return row["trip_id"]
    if not row.get("assigned_truck_id") or row.get("status_id") not in (2, 3, 4, 5, 7):
        return None
    if truck_reqs is None:
        return None
    tid = compute_trip_id(truck_reqs, row.get("id"))
    if tid and row.get("id"):
        row["trip_id"] = tid
        if LOCAL_MODE:
            for x in _store["truck_requests"]:
                if x.get("id") == row["id"] and not x.get("trip_id"):
                    x["trip_id"] = tid
                    break
        else:
            db_x("UPDATE truck_requests SET trip_id=%s WHERE id=%s AND trip_id IS NULL", (tid, row["id"]))
    return tid

def freeze_trip_ids_on_truck(truck_id):
    if not truck_id:
        return
    if LOCAL_MODE:
        active = [x for x in _store["truck_requests"]
                  if x.get("assigned_truck_id") == truck_id
                  and x.get("status_id") in (2, 3)
                  and x.get("drop_sequence") is not None]
        for x in active:
            if not x.get("trip_id"):
                x["trip_id"] = compute_trip_id(active, x["id"])
            if x.get("trip_id") and x.get("drop_sequence"):
                base = x["trip_id"].rsplit("-", 1)[0]
                x["trip_id"] = f"{base}-{_trip_letter(x.get('drop_sequence'))}"
        for b in {trip_base(x.get("trip_id")) for x in active if x.get("trip_id")}:
            reletter_trip(b)
        return
    active = db_q("""SELECT id, request_number, status_id, drop_sequence, trip_id,
        assigned_truck_id, account_id FROM truck_requests
        WHERE assigned_truck_id=%s AND status_id IN (2,3) AND drop_sequence IS NOT NULL""",
        (truck_id,))
    for x in active:
        orig = x.get("trip_id")
        tid = orig or compute_trip_id(active, x["id"])
        if tid and x.get("drop_sequence"):
            base = tid.rsplit("-", 1)[0]
            tid = f"{base}-{_trip_letter(x.get('drop_sequence'))}"
        x["trip_id"] = tid
        if tid and tid != orig:
            db_x("UPDATE truck_requests SET trip_id=%s WHERE id=%s", (tid, x["id"]))
    for b in {trip_base(x.get("trip_id")) for x in active if x.get("trip_id")}:
        reletter_trip(b)

# Trip numbering: a trip is a batch of requests sharing the base of the trip id
# ('ACTS-000078-A' -> 'ACTS-000078'). Drop numbers inside a batch are always 1..n
# and the trip letter is the letter of that drop number, so whenever a member leaves
# the batch the rest have to be pushed up together.

def trip_group_rows(base):
    """Still-active members of a trip that carry a drop number."""
    if not base:
        return []
    if LOCAL_MODE:
        return [r for r in _store["truck_requests"]
                if r.get("trip_id") and r.get("drop_sequence") is not None
                and trip_base(r["trip_id"]) == base and r.get("status_id") in (2, 3, 6)]
    rows = db_q("""SELECT id, status_id, drop_sequence, trip_id, assigned_truck_id, vendor_id,
        truck_type_id, origin_port_id, destination_port_id, booking_date FROM truck_requests
        WHERE status_id IN (2,3,6) AND drop_sequence IS NOT NULL AND trip_id IS NOT NULL
        AND (trip_id=%s OR trip_id LIKE %s)""", (base, f"{base}-%"))
    return [r for r in rows if trip_base(r.get("trip_id")) == base]

def trip_drop_started(base):
    """True once the driver has arrived at (or unloaded / finished) any drop of the trip.
    Until then an In Transit trip (departed) can still have its drop # rearranged."""
    if not base:
        return False
    keys = ("arrived_dest_datetime", "start_unloading_datetime", "end_unloading_datetime")
    if LOCAL_MODE:
        rows = [r for r in _store["truck_requests"] if r.get("trip_id") and trip_base(r["trip_id"]) == base]
    else:
        rows = [r for r in db_q("""SELECT trip_id, status_id, arrived_dest_datetime, start_unloading_datetime,
            end_unloading_datetime FROM truck_requests WHERE trip_id=%s OR trip_id LIKE %s""", (base, f"{base}-%"))
            if trip_base(r.get("trip_id")) == base]
    return any(r.get("status_id") == 4 or any(r.get(k) for k in keys) for r in rows if r.get("status_id") not in (5, 7))

def trip_group_dropped(base):
    """Every member of a trip that still carries a drop number, whatever its status.
    Used to tell a number that was freed (its request went back to Pending) from one
    that is simply held by a trip member that already finished."""
    if not base:
        return []
    if LOCAL_MODE:
        return [r for r in _store["truck_requests"]
                if r.get("trip_id") and r.get("drop_sequence") is not None
                and trip_base(r["trip_id"]) == base]
    rows = db_q("""SELECT id, status_id, drop_sequence, trip_id FROM truck_requests
        WHERE drop_sequence IS NOT NULL AND trip_id IS NOT NULL
        AND (trip_id=%s OR trip_id LIKE %s)""", (base, f"{base}-%"))
    return [r for r in rows if trip_base(r.get("trip_id")) == base]

def trip_group_is_gapped(rows):
    seqs = sorted(r.get("drop_sequence") or 0 for r in rows)
    return seqs != list(range(1, len(seqs) + 1))

def _trip_estimated_cost(row, seq, primary_dest=None):
    return price_request(row, row.get("vendor_id"), row.get("truck_type_id"), primary_dest, drop_seq=seq)[1]

def apply_trip_order(base, ordered):
    """Write drop numbers 1..n and their trip letters for a trip, in the given order."""
    if not base or not ordered:
        return 0
    changed = 0
    for i, row in enumerate(ordered, start=1):
        seq, tid = i, f"{base}-{_trip_letter(i)}"
        if row.get("drop_sequence") == seq and trip_base(row.get("trip_id")) == base:
            continue   # number already right; the letter is set by stop below
        changed += 1
        if LOCAL_MODE:
            src = next((x for x in _store["truck_requests"] if x["id"] == row["id"]), None)
            if not src:
                continue
            src["drop_sequence"], src["trip_id"] = seq, tid
            if not src.get("assigned_truck_id"):
                src["estimated_cost"] = _trip_estimated_cost(src, seq, ordered[0].get("destination_port_id"))
        else:
            db_x("UPDATE truck_requests SET drop_sequence=%s, trip_id=%s WHERE id=%s", (seq, tid, row["id"]))
            if not row.get("assigned_truck_id"):
                db_x("UPDATE truck_requests SET estimated_cost=%s WHERE id=%s",
                     (_trip_estimated_cost(row, seq, ordered[0].get("destination_port_id")), row["id"]))
    # Trip letters by stop (same destination back to back share one letter).
    changed += reletter_trip(base)
    reprice_trip(base)   # shares follow the new drop order (Rate/Trip on drop 1, extra ports)
    return changed

def resequence_trip(base, ordered=None):
    """Push a trip's remaining members up so the drop numbers are 1..n again."""
    if not base:
        return 0
    rows = trip_group_rows(base) if ordered is None else list(ordered)
    if ordered is None:
        rows.sort(key=lambda r: (r.get("drop_sequence") or 0, r.get("id") or 0))
    return apply_trip_order(base, rows)

def resequence_trip_if_freed(base):
    """Renumber a trip only when one of its numbers was truly freed — the request holding
    it went back to Pending. A number still held by a Delivered/Cancelled member stays
    put, exactly as it does on a truck trip."""
    if not base:
        return 0
    if not trip_group_is_gapped(trip_group_rows(base)):
        return 0
    if not trip_group_is_gapped(trip_group_dropped(base)):
        return 0
    return resequence_trip(base)

def trip_counts_for(row, cache):
    """(active_trip_count, is_consolidated) for a request that has no truck of its own.
    A trip left short by a revert is repaired the moment it is seen, so drop numbers
    never stay behind on screen."""
    base = trip_base(row.get("trip_id"))
    if not base or row.get("status_id") not in (2, 3, 6):
        return 0, False
    grp = cache.get(base)
    if grp is None:
        grp = trip_group_rows(base)
        if resequence_trip_if_freed(base):
            grp = trip_group_rows(base)
        cache[base] = grp
    # The rows being rendered were read before any repair, so hand them the repaired numbers.
    for g in grp:
        if g.get("id") == row.get("id"):
            if g.get("drop_sequence") is not None:
                row["drop_sequence"] = g.get("drop_sequence")
            row["trip_id"] = g.get("trip_id") or row.get("trip_id")
            break
    active = [x for x in grp if x.get("status_id") in (2, 3)]
    return len(active), row.get("status_id") in (2, 3) and len(active) > 1

def _ensure_trip_id_before_terminal(row, truck_peers):
    if row.get("trip_id") or not row.get("assigned_truck_id"):
        return
    active = [p for p in truck_peers
              if p.get("status_id") in (2, 3) and p.get("drop_sequence") is not None]
    sibling = next((p for p in active if p.get("trip_id")), None)
    if sibling:
        base = sibling["trip_id"].rsplit("-", 1)[0]
        row["trip_id"] = f"{base}-{_trip_letter(row.get('drop_sequence'))}"
        return
    if active:
        row["trip_id"] = compute_trip_id(active + [row], row["id"])
    else:
        row["trip_id"] = compute_trip_id([row], row["id"])

def rate_in_range(rate, ref_date):
    if not rate: return False
    eff = str(rate.get("effective_date") or "")[:10]
    exp = str(rate.get("expiry_date") or "")[:10]
    rd = str(ref_date or "")[:10]
    if not rd: return True
    if eff and rd < eff: return False
    if exp and rd > exp: return False
    return True

RATE_CARD_COLS = """id, vendor_id, truck_type_id, origin_port_id, rate_per_trip, default_rate,
    destination_drops, destination_port_id, effective_date, expiry_date, foul_trip_pct, fuel_surcharge_pct,
    origin_city, destination_city"""

def _all_vendor_cards(vendor_id, truck_type_id):
    if LOCAL_MODE:
        return [vr for vr in _store["vendor_rates"]
                if vr.get("vendor_id") == vendor_id and vr.get("truck_type_id") == truck_type_id and vr.get("is_active", True)]
    try:
        return db_q(f"SELECT {RATE_CARD_COLS} FROM vendor_rates WHERE vendor_id=%s AND truck_type_id=%s AND is_active=1 ORDER BY id",
                    (vendor_id, truck_type_id))
    except Exception:   # V56 not applied yet: no city columns (cities come from the ports)
        return db_q("""SELECT id, vendor_id, truck_type_id, origin_port_id, rate_per_trip, default_rate, destination_drops,
            destination_port_id, effective_date, expiry_date, foul_trip_pct, fuel_surcharge_pct FROM vendor_rates
            WHERE vendor_id=%s AND truck_type_id=%s AND is_active=1 ORDER BY id""", (vendor_id, truck_type_id))

def rate_cards(vendor_id, truck_type_id, origin_city, dest_city=None, ref_date=None, cache=None):
    """Active rate cards of a vendor / truck type / origin city (and destination city when
    given) that are valid on ref_date, the latest-starting first."""
    if not vendor_id or not truck_type_id or not city_norm(origin_city):
        return []
    key = ("cards", vendor_id, truck_type_id)
    if cache is not None and key in cache:
        cards = cache[key]
    else:
        cards = _all_vendor_cards(vendor_id, truck_type_id)
        if cache is not None:
            cache[key] = cards
    oc = city_norm(origin_city)
    cards = [c for c in cards if city_norm(card_origin_city(c)) == oc]
    if dest_city is not None:
        dc = city_norm(dest_city)
        cards = [c for c in cards if city_norm(card_dest_city(c)) == dc]
    if ref_date is not None:
        cards = [c for c in cards if rate_in_range(c, ref_date)]
    return sorted(cards, key=lambda c: (str(c.get("effective_date") or ""), c.get("id") or 0), reverse=True)

def _trip_members(base, cache=None):
    """Members of a trip for pricing (Cancelled left out)."""
    if not base:
        return []
    key = ("trip", base)
    if cache is not None and key in cache:
        return cache[key]
    if LOCAL_MODE:
        rows = [r for r in _store["truck_requests"] if r.get("trip_id") and trip_base(r["trip_id"]) == base]
    else:
        rows = [r for r in db_q("""SELECT id, trip_id, drop_sequence, origin_port_id, destination_port_id, status_id,
            arrived_pickup_datetime, final_call_datetime, call_datetime, booking_date FROM truck_requests
            WHERE trip_id=%s OR trip_id LIKE %s""", (base, f"{base}-%")) if trip_base(r.get("trip_id")) == base]
    rows = [r for r in rows if r.get("status_id") != 5]
    if cache is not None:
        cache[key] = rows
    return rows

def trip_price_date(row, members=None):
    """The date a trip is priced on (rate card and Fuel Surcharge / VAT validity): its
    Arrived pickup date; before the driver arrives, the Final Call date, else the Initial
    Call (TBC) date, else the booking date."""
    rows = list(members or []) or [row]
    for k in ("arrived_pickup_datetime", "final_call_datetime", "call_datetime", "booking_date"):
        vals = sorted(str(r.get(k))[:10] for r in rows + [row] if r.get(k))
        if vals:
            return vals[0]
    return datetime.now(_GMT8).strftime("%Y-%m-%d")

def trip_primary_dest(row, cache=None):
    """Destination of drop 1 of the request's trip (its own destination when it has no trip)."""
    base = trip_base(row.get("trip_id"))
    if not base:
        return row.get("destination_port_id")
    if cache is not None and base in cache:
        return cache[base] or row.get("destination_port_id")
    if LOCAL_MODE:
        mem = [r for r in _store["truck_requests"] if r.get("trip_id") and trip_base(r["trip_id"]) == base
               and r.get("status_id") != 5]
    else:
        mem = [r for r in db_q("""SELECT trip_id, drop_sequence, destination_port_id, status_id FROM truck_requests
            WHERE trip_id=%s OR trip_id LIKE %s""", (base, f"{base}-%")) if trip_base(r.get("trip_id")) == base
            and r.get("status_id") != 5]
    mem = [r for r in mem if r.get("drop_sequence") is not None] or mem
    first = min(mem, key=lambda r: (r.get("drop_sequence") or 99, r.get("trip_id") or ""), default=None)
    dest = first.get("destination_port_id") if first else None
    if cache is not None:
        cache[base] = dest
    return dest or row.get("destination_port_id")

def price_request(row, vendor_id, truck_type_id, primary_dest=None, cache=None, drop_seq=None):
    """(rate card, amount, basis) of one request - its share of the trip's price:
      drop 1                                  -> Rate/Trip
      a port the trip already visits earlier  -> 0 ("Same destination port")
      any other port                          -> Additional drop rate
    on the trip's card (vendor / truck type / origin city / destination city of drop 1, valid
    on the trip's price date). drop_seq overrides the row's own drop number (a trip being built)."""
    seq = drop_seq if drop_seq is not None else row.get("drop_sequence")
    base = trip_base(row.get("trip_id"))
    members = _trip_members(base, cache) if base else []
    if primary_dest is None:
        primary_dest = row.get("destination_port_id") if _is_first_drop(seq) else trip_primary_dest(row)
    origin = row.get("origin_port_id")
    if base and not _is_first_drop(seq):
        first = min((m for m in members if m.get("drop_sequence") is not None),
                    key=lambda m: (m.get("drop_sequence"), m.get("id") or 0), default=None)
        origin = (first or {}).get("origin_port_id") or origin   # same city for every pickup
    cards = rate_cards(vendor_id, truck_type_id, port_city(origin), port_city(primary_dest),
                       trip_price_date(row, members), cache)
    if not cards:
        return None, 0, ""
    card = cards[0]
    if _is_first_drop(seq):
        return card, float(card.get("rate_per_trip", 0) or 0), "Rate/Trip"
    dest = row.get("destination_port_id")
    try:
        s = int(seq)
    except (TypeError, ValueError):
        s = None
    earlier = {primary_dest} | {m.get("destination_port_id") for m in members
                                if m.get("id") != row.get("id") and s is not None
                                and m.get("drop_sequence") is not None and m.get("drop_sequence") < s}
    if dest in earlier:
        return card, 0.0, "Same destination port"
    return card, float(card.get("default_rate", 0) or 0), "Additional drop"

def trip_quote(vendor_id, truck_type_id, dest_ports, origin_port_id, ref_date, cache=None):
    """Price of a trip being planned (Pending Allocation): Rate/Trip of the card for drop 1's
    destination city + Additional drop rate x each further distinct destination port.
    Returns (card, total) - card None when the vendor has no rate."""
    dest_ports = [d for d in dest_ports if d]
    if not dest_ports:
        return None, 0.0
    cards = rate_cards(vendor_id, truck_type_id, port_city(origin_port_id), port_city(dest_ports[0]), ref_date, cache)
    if not cards:
        return None, 0.0
    card = cards[0]
    extra = len(dict.fromkeys(dest_ports)) - 1
    return card, float(card.get("rate_per_trip") or 0) + extra * float(card.get("default_rate") or 0)

def reprice_trip(base):
    """Estimated Cost of every open request (Allocated / In Transit / On Hold) of a trip from
    its rate card - run after a trip is built or changed so shares follow the drop order."""
    if not base:
        return 0
    cache, n = {}, 0
    if LOCAL_MODE:
        rows = [r for r in _store["truck_requests"] if r.get("trip_id") and trip_base(r["trip_id"]) == base
                and r.get("status_id") in (2, 3, 6)]
    else:
        rows = [r for r in db_q("""SELECT tr.id, tr.trip_id, tr.drop_sequence, tr.origin_port_id, tr.destination_port_id,
            tr.status_id, tr.arrived_pickup_datetime, tr.final_call_datetime, tr.call_datetime, tr.booking_date,
            COALESCE(tr.vendor_id, tk.vendor_id) AS v_id, COALESCE(tr.truck_type_id, tk.truck_type_id) AS tt_id,
            tr.estimated_cost FROM truck_requests tr LEFT JOIN trucks tk ON tk.id=tr.assigned_truck_id
            WHERE tr.status_id IN (2,3,6) AND (tr.trip_id=%s OR tr.trip_id LIKE %s)""", (base, f"{base}-%"))
                if trip_base(r.get("trip_id")) == base]
    for r in rows:
        if LOCAL_MODE:
            truck = next((t for t in _store["trucks"] if t["id"] == r.get("assigned_truck_id")), None) if r.get("assigned_truck_id") else None
            vid = r.get("vendor_id") or (truck or {}).get("vendor_id")
            ttid = r.get("truck_type_id") or (truck or {}).get("truck_type_id")
        else:
            vid, ttid = r.get("v_id"), r.get("tt_id")
        card, est, _ = price_request(r, vid, ttid, None, cache)
        if not card:
            continue
        if abs(float(r.get("estimated_cost") or 0) - est) > 0.004:
            n += 1
            if LOCAL_MODE:
                r["estimated_cost"] = est
            else:
                db_x("UPDATE truck_requests SET estimated_cost=%s WHERE id=%s", (est, r["id"]))
    return n

def find_best_rate(vendor_id, truck_type_id, origin_port_id, dest_port_id, booking_date=None):
    cards = rate_cards(vendor_id, truck_type_id, port_city(origin_port_id), port_city(dest_port_id), booking_date)
    return cards[0] if cards else None

def best_rate_for(vendor_id, truck_type_id, origin_port_id, dest_port_id, booking_date=None):
    """Same match as find_best_rate (kept for older callers)."""
    return find_best_rate(vendor_id, truck_type_id, origin_port_id, dest_port_id, booking_date=booking_date)

def backfill_rate_estimated_costs(vendor_id, truck_type_id, origin_city):
    """Re-price the open trips (Allocated / In Transit / On Hold) of a rate card's vendor,
    truck type and origin city after the card changed. Delivered and Foul Trip requests are
    priced by Cost Analysis (with any Edit Cost of their trip)."""
    oc = city_norm(origin_city)
    if not vendor_id or not truck_type_id or not oc:
        return
    if LOCAL_MODE:
        bases = set()
        for r in _store["truck_requests"]:
            if r.get("status_id") not in (2, 3, 6) or not r.get("trip_id"):
                continue
            truck = next((t for t in _store["trucks"] if t["id"] == r.get("assigned_truck_id")), None) if r.get("assigned_truck_id") else None
            if (r.get("vendor_id") or (truck or {}).get("vendor_id")) != vendor_id:
                continue
            if (r.get("truck_type_id") or (truck or {}).get("truck_type_id")) != truck_type_id:
                continue
            if city_norm(port_city(r.get("origin_port_id"))) == oc:
                bases.add(trip_base(r["trip_id"]))
    else:
        rows = db_q("""SELECT tr.trip_id, tr.origin_port_id FROM truck_requests tr
            LEFT JOIN trucks tk ON tr.assigned_truck_id=tk.id
            WHERE tr.status_id IN (2,3,6) AND tr.trip_id IS NOT NULL
            AND COALESCE(tr.vendor_id, tk.vendor_id)=%s AND COALESCE(tr.truck_type_id, tk.truck_type_id)=%s""",
            (vendor_id, truck_type_id))
        bases = {trip_base(r["trip_id"]) for r in rows if city_norm(port_city(r.get("origin_port_id"))) == oc}
    for b in bases:
        if b:
            reprice_trip(b)

def _rate_groups(active):
    """Split a truck's open requests into their trips; each trip is priced on its own."""
    groups = {}
    for r in active:
        key = trip_base(r.get("trip_id")) or f"req-{r.get('id')}"
        groups.setdefault(key, []).append(r)
    out = []
    for rs in groups.values():
        primary = next((r for r in rs if r.get("drop_sequence") == 1), None)
        if not primary:
            primary = min((r for r in rs if r.get("drop_sequence") is not None),
                          key=lambda x: x["drop_sequence"], default=None)
        if primary:
            out.append((primary, rs))
    return out

def recalculate_trip_rates(truck_id):
    """Recalculate rates for all active requests on a truck, trip by trip. Each request is
    priced by its own destination (see pick_rate); the trip's drop 1 decides which card
    supplies an Additional Destination Drop / Default Rate."""
    if not truck_id: return
    if LOCAL_MODE:
        truck = next((t for t in _store["trucks"] if t["id"] == truck_id), None)
        if not truck: return
        active = [r for r in _store["truck_requests"]
            if r.get("assigned_truck_id") == truck_id and r.get("status_id") not in (4, 5)]
        for primary, rs in _rate_groups(active):
            primary_dest = primary.get("destination_port_id")
            for r in rs:
                card, est, _ = price_request(r, truck.get("vendor_id"), r.get("truck_type_id") or truck.get("truck_type_id"), primary_dest)
                if not card: continue
                r["estimated_cost"] = est
                if r.get("status_id") not in (4, 5):
                    r["actual_cost"] = 0
        return
    truck = db_1("SELECT vendor_id, truck_type_id FROM trucks WHERE id=%s", (truck_id,))
    if not truck: return
    active = db_q("SELECT id, trip_id, origin_port_id, destination_port_id, drop_sequence, truck_type_id, booking_date, status_id FROM truck_requests WHERE assigned_truck_id=%s AND status_id NOT IN (4,5)", (truck_id,))
    ccache = {}
    for primary, rs in _rate_groups(active):
        primary_dest = primary.get("destination_port_id")
        for r in rs:
            card, est, _ = price_request(r, truck["vendor_id"], r.get("truck_type_id") or truck["truck_type_id"], primary_dest, ccache)
            if not card: continue
            db_x("UPDATE truck_requests SET estimated_cost=%s, actual_cost=0 WHERE id=%s", (est, r["id"]))

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def row2d(r):
    if r is None: return None
    if isinstance(r, dict):
        return {k: (v.strftime("%Y-%m-%d %H:%M:%S") if isinstance(v, datetime) else v.strftime("%Y-%m-%d") if isinstance(v, date) else float(v) if isinstance(v, Decimal) else v) for k, v in r.items()}
    return r

def db_q(sql, p=None):
    db = get_db()
    if not db: return []
    try:
        with db.cursor() as c: c.execute(sql, p); return [row2d(r) for r in c.fetchall()]
    finally: db.close()

def db_1(sql, p=None):
    db = get_db()
    if not db: return None
    try:
        with db.cursor() as c: c.execute(sql, p); r = c.fetchone(); return row2d(r)
    finally: db.close()

def db_x(sql, p=None):
    db = get_db()
    if not db: return 0
    try:
        with db.cursor() as c: c.execute(sql, p); db.commit(); return c.rowcount
    finally: db.close()

def db_i(sql, p=None):
    db = get_db()
    if not db: return 0
    try:
        with db.cursor() as c: c.execute(sql, p); db.commit(); return c.lastrowid
    finally: db.close()

def gen_req_no():
    day = datetime.now().strftime("%Y%m%d")
    return f"REQ-{day}-{next_seq_string(f'req:{day}', width0=3)}"

def geodesic_distance_km(lat1, lon1, lat2, lon2):
    if lat1 is None or lon1 is None or lat2 is None or lon2 is None:
        return None
    R = 6371.0
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = math.sin(dlat / 2)**2 + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlon / 2)**2
    return round(R * 2 * math.asin(math.sqrt(a)), 1)

def get_port_coords_map():
    ports = []
    if LOCAL_MODE:
        ports = [{"id": p["id"], "latitude": p.get("latitude"), "longitude": p.get("longitude")} for p in _store["ports"]]
    else:
        ports = db_q("SELECT id, latitude, longitude FROM ports WHERE is_active=1")
    return {p["id"]: (float(p["latitude"]), float(p["longitude"])) if p.get("latitude") and p.get("longitude") else None for p in ports}

def compute_distance_for_request(req, coords_map, prev_port_id=None):
    if prev_port_id is None:
        origin_coords = coords_map.get(req.get("origin_port_id"))
    else:
        origin_coords = coords_map.get(prev_port_id)
    dest_coords = coords_map.get(req.get("destination_port_id"))
    if origin_coords and dest_coords:
        return geodesic_distance_km(origin_coords[0], origin_coords[1], dest_coords[0], dest_coords[1])
    return None

def add_distances_to_requests(reqs, coords_map):
    trips = {}
    for r in reqs:
        ds = r.get("drop_sequence")
        trip_key = r.get("trip_id")
        if trip_key and ds is not None:
            trips.setdefault(trip_key, []).append(r)
        elif (not trip_key) and r.get("assigned_truck_id") and ds is not None and r.get("status_id") in (2, 3):
            trips.setdefault(("truck", r["assigned_truck_id"]), []).append(r)
        elif r.get("status_id") != 1:
            r["distance_km"] = compute_distance_for_request(r, coords_map)
    for key in trips:
        group = trips[key]
        group.sort(key=lambda x: x.get("drop_sequence") or 0)
        prev_dest = None
        for r in group:
            if r.get("drop_sequence") == 1 or prev_dest is None:
                r["distance_km"] = compute_distance_for_request(r, coords_map)
            else:
                r["distance_km"] = compute_distance_for_request(r, coords_map, prev_port_id=prev_dest)
            prev_dest = r.get("destination_port_id")
    for r in reqs:
        # A Pending request is not on any trip, so it has no distance to travel.
        if r.get("status_id") == 1:
            r["distance_km"] = None
        elif "distance_km" not in r:
            r["distance_km"] = None

def gen_name_from_email(email):
    local = email.split("@")[0]
    parts = local.replace(".", " ").replace("_", " ").replace("-", " ").split()
    return " ".join(p.capitalize() for p in parts) if parts else email

def is_hash_name(name):
    if not name or len(name) < 20: return False
    return all(c in "0123456789abcdef" for c in name)

# The Driver/Fleet role only uses the Scanning App: these are the only app (SSO)
# endpoints it may call. The scanning app itself signs in with a driver / fleet
# account, so its /api/scan/* endpoints never go through get_user().
DRIVER_FLEET_ROLE = "driver_fleet"
DRIVER_FLEET_PATHS = {"/api/me", "/api/local-mode", "/api/role-visibility"}

def get_user(request: Request):
    u = _get_user_row(request)
    if u and u.get("role") == DRIVER_FLEET_ROLE:
        path = request.url.path
        if path not in DRIVER_FLEET_PATHS and not path.startswith("/api/scan/") and _driver_fleet_scan_only():
            raise HTTPException(403, "The Driver/Fleet role can only use the Scanning App")
    return u

def _driver_fleet_scan_only():
    """True while Role Visibility gives Driver/Fleet nothing but the Scanning App
    (the default). Once a master admin grants it more pages it is a normal role."""
    try:
        cfg = _merge_role_visibility(_load_role_visibility_cfg() or DEFAULT_ROLE_VISIBILITY)
    except Exception:
        return True
    return all(p == SCAN_PAGE or p in HELP_PAGES for p in (cfg.get(DRIVER_FLEET_ROLE) or []))

def _get_user_row(request: Request):
    sync_u = _SYNC_USER.get()
    if sync_u:
        return sync_u
    email = request.headers.get("X-Forwarded-Email") or "nigel.ng@ninjavan.co"
    name = request.headers.get("X-Forwarded-User") or email
    if LOCAL_MODE:
        # Local-only identity override for trying other roles on the dev machine.
        # Inert when a real DATABASE_URL is present (query param is simply ignored).
        email = request.query_params.get("__email") or email
        name = request.query_params.get("__user") or name
    if is_hash_name(name):
        name = gen_name_from_email(email)
    if LOCAL_MODE:
        for u in _store["users"]:
            if u["email"] == email:
                if is_hash_name(u["name"]):
                    u["name"] = name
                return u
        uid = nid("users")
        u = {"id": uid, "email": email, "name": name, "role": "new_user", "is_active": True, "created_at": nows(), "updated_at": nows()}
        _store["users"].append(u)
        return u
    u = db_1("SELECT * FROM users WHERE email=%s", (email,))
    if u:
        if is_hash_name(u["name"]):
            db_x("UPDATE users SET name=%s WHERE id=%s", (name, u["id"]))
            u["name"] = name
        return u
    try:
        db_x("INSERT INTO users (email,name,role) VALUES (%s,%s,'new_user')", (email, name))
    except Exception:
        db_x("INSERT INTO users (email,name,role) VALUES (%s,%s,'normal_user')", (email, name))
    return db_1("SELECT * FROM users WHERE email=%s", (email,))

def require_admin(request):
    u = get_user(request)
    if u["role"] not in ("master_admin", "admin"): raise HTTPException(403, "Admin access required")
    return u

def require_master(request):
    u = get_user(request)
    if u["role"] != "master_admin": raise HTTPException(403, "Master admin access required")
    return u

_PAGE_NAMES = {"page-security": "Page Password & Logs", "storage-usage": "Storage Usage",
               "chat-alerts": "Google Chat Alerts", "drive-backup": "Google Drive Backup"}

def _role_pages(role):
    """Pages a role may open, from the saved Role Visibility (same rules as the menu)."""
    cfg = _merge_role_visibility(_load_role_visibility_cfg() or DEFAULT_ROLE_VISIBILITY)
    pages = cfg.get(role)
    return pages if isinstance(pages, list) else []

def _admin_tools_barred(role):
    """Vendor and Driver/Fleet roles can never hold the admin tool pages: a Drive backup
    key reads every vendor's files, and the page password / Chat webhook are internal."""
    role = str(role or "")
    return role == "vendor" or role == DRIVER_FLEET_ROLE or is_vendor_role(role)

def has_page(user, page):
    role = (user or {}).get("role", "")
    if page in ADMIN_TOOL_PAGES and _admin_tools_barred(role):
        return False
    return page in _role_pages(role)

def require_page(request, page):
    """403 unless the caller's role has this page ticked on Role Visibility."""
    u = get_user(request)
    if not has_page(u, page):
        raise HTTPException(403, f"Your role does not have access to {_PAGE_NAMES.get(page, page)}")
    return u

# ---------------------------------------------------------------------------
# Roles: base roles, "New User" (no access) and dynamic Vendor - "<name>" roles
# ---------------------------------------------------------------------------

VENDOR_ROLE_PREFIX = "Vendor - "
BASE_ROLES = ("viewer", "normal_user", "admin", "master_admin", "new_user", "driver_fleet")
SCAN_PAGE = "scan-app"
DEFAULT_VENDOR_PAGES = ["dashboard", "masterlist", "vendor-trucks", "fleet", "scan-app", "user-guide", "guide-vendor", "guide-driver"]
# Simplified step-by-step user guide: shown to every role except New User.
GUIDE_PAGE = "user-guide"
VENDOR_GUIDE_PAGE = "guide-vendor"
DRIVER_GUIDE_PAGE = "guide-driver"
# Help pages never widen what a role can do, so they do not take Driver/Fleet out of
# "Scanning App only" mode (the driver guide is opened from inside the scanning app).
HELP_PAGES = {GUIDE_PAGE, VENDOR_GUIDE_PAGE, DRIVER_GUIDE_PAGE}
ROLE_GUIDES_MARKER = "_role_guides_v1"
# Marker stored with the config: once present, Admin has already lost Role Visibility
# (only a Master Admin can save it). Configs saved before get it removed from Admin once;
# after that the master admin may tick it again and that choice is kept.
RV_ADMIN_MARKER = "_rv_admin_off_v1"
# Driver / Fleet Accounts used to be its own page beside Vendor Truck Assignment. It is now
# part of Fleet Management: a role that had the old page gets Fleet Management instead.
VT_PAGE = "vendor-trucks"
DA_PAGE = "driver-accounts"
FLEET_PAGE = "fleet"

def _fold_da_page(pages):
    """Old 'driver-accounts' grant -> 'fleet' (the two pages were merged)."""
    if not isinstance(pages, list) or DA_PAGE not in pages:
        return pages
    out = [p for p in pages if p != DA_PAGE]
    if FLEET_PAGE not in out:
        out.append(FLEET_PAGE)
    return out
ROLE_LABELS_BASE = {
    "viewer": "Viewer", "normal_user": "Normal User", "admin": "Admin",
    "master_admin": "Master Admin", "new_user": "New User (no access)",
    "driver_fleet": "Driver/Fleet",
}
# Master admins may rename roles; the amended names live beside the page grants
# in the role_visibility config under this reserved key (never a role itself).
ROLE_LABELS_KEY = "role_labels"

def clean_role_labels(labels) -> dict:
    """Plain-text only: strip angle brackets, cap length, drop empties."""
    if not isinstance(labels, dict): return {}
    out = {}
    for k, v in labels.items():
        if not isinstance(v, str): continue
        v = v.replace("<", "").replace(">", "").strip()
        if v: out[str(k)] = v[:64]
    return out

def is_vendor_role(role) -> bool:
    return bool(role) and str(role).startswith(VENDOR_ROLE_PREFIX)

def vendor_name_from_role(role):
    return role[len(VENDOR_ROLE_PREFIX):] if is_vendor_role(role) else None

def all_vendors():
    if LOCAL_MODE: return [row2d(v) for v in _store["vendors"]]
    return db_q("SELECT * FROM vendors WHERE is_active=1 ORDER BY name")

def vendor_role_names():
    return [VENDOR_ROLE_PREFIX + (v.get("name") or "") for v in all_vendors()]

def vendor_id_for_role(role):
    vn = vendor_name_from_role(role)
    if not vn: return None
    vn = vn.strip().lower()
    v = next((x for x in all_vendors() if (x.get("name") or "").strip().lower() == vn), None)
    return v.get("id") if v else None

def vendor_scope(request):
    """Vendor id when the caller holds a vendor role, else None (no scope)."""
    u = get_user(request)
    if is_vendor_role(u.get("role", "")):
        vid = vendor_id_for_role(u["role"])
        if vid is None: raise HTTPException(403, "This vendor role is not linked to a vendor")
        return vid, u
    return None, u

def require_vendor(request):
    u = get_user(request)
    if not is_vendor_role(u.get("role", "")):
        raise HTTPException(403, "Vendor access required")
    vid = vendor_id_for_role(u["role"])
    if vid is None: raise HTTPException(403, "This vendor role is not linked to a vendor")
    return u, vid

def require_vendor_or_admin(request):
    """Vendor (scoped) or admin (unscoped). Viewers/others 403."""
    u = get_user(request)
    if is_vendor_role(u.get("role", "")):
        vid = vendor_id_for_role(u["role"])
        if vid is None: raise HTTPException(403, "This vendor role is not linked to a vendor")
        return u, vid
    if u["role"] in ("master_admin", "admin"):
        return u, None
    raise HTTPException(403, "Vendor access required")

def _owned_by_vendor(item, scope_vid):
    """True when a truck request belongs to the scoped vendor."""
    if scope_vid is None: return True
    if not item: return False
    if item.get("vendor_id") == scope_vid: return True
    if item.get("assigned_truck_id"):
        if LOCAL_MODE:
            truck = next((t for t in _store["trucks"] if t["id"] == item["assigned_truck_id"]), None)
        else:
            truck = db_1("SELECT vendor_id FROM trucks WHERE id=%s", (item["assigned_truck_id"],))
        return bool(truck and truck.get("vendor_id") == scope_vid)
    return False

def normalise_trip_drop_numbers():
    """Repair trips whose drop numbers carried on from another trip on the same truck
    (e.g. a 1-drop trip numbered 5/E because the truck already had 4 drops). Every trip
    is renumbered 1..n in its existing order and its letters follow. Idempotent: a trip
    already numbered 1..n is left alone."""
    if LOCAL_MODE:
        rows = [x for x in _store["truck_requests"] if x.get("trip_id") and x.get("drop_sequence") is not None]
    else:
        rows = db_q("""SELECT id, trip_id, drop_sequence, status_id, assigned_truck_id, vendor_id,
            truck_type_id, origin_port_id, destination_port_id, booking_date
            FROM truck_requests WHERE trip_id IS NOT NULL AND drop_sequence IS NOT NULL""")
    groups = {}
    for r in rows:
        b = trip_base(r.get("trip_id"))
        if b and not b.startswith("req-"):
            groups.setdefault(b, []).append(r)
    fixed, trucks = 0, set()
    for base, rs in groups.items():
        rs.sort(key=lambda r: (r.get("drop_sequence") or 0, r.get("id") or 0))
        # Every trip, open or finished: letters by stop (same destination back to back share
        # a letter). The old version gave finished trips one letter per drop and wrote it
        # back on every start-up (11ELEVEN-00713 became -A..-H after delivery). Cancelled /
        # Foul Trip members keep their own ID.
        live = [dict(r, drop_sequence=i + 1) for i, r in enumerate(rs) if r.get("status_id") not in (5, 7)]
        stop = trip_stop_letters(live)
        want = [(i + 1, f"{base}-{stop[r['id']]}" if r["id"] in stop else r.get("trip_id"))
                for i, r in enumerate(rs)]
        if [(r.get("drop_sequence"), r.get("trip_id")) for r in rs] == want:
            continue
        fixed += 1
        for r, (seq, tid) in zip(rs, want):
            if r.get("drop_sequence") == seq and r.get("trip_id") == tid:
                continue
            if r.get("drop_sequence") != seq:
                if LOCAL_MODE:
                    r["drop_sequence"] = seq
                else:
                    db_x("UPDATE truck_requests SET drop_sequence=%s WHERE id=%s", (seq, r["id"]))
            if r.get("trip_id") != tid:
                _set_trip_id_everywhere(r, tid)   # request + truck history archive
            if r.get("status_id") in (2, 3, 6, 7):
                if r.get("assigned_truck_id"):
                    trucks.add(r["assigned_truck_id"])
                elif r.get("status_id") in (2, 3, 6):
                    cost = _trip_estimated_cost(r, seq)
                    if LOCAL_MODE:
                        r["estimated_cost"] = cost
                    else:
                        db_x("UPDATE truck_requests SET estimated_cost=%s WHERE id=%s", (cost, r["id"]))
    for tid in trucks:
        recalculate_trip_rates(tid)
    return fixed

@app.on_event("startup")
def _startup_normalise_drops():
    try:
        n = normalise_trip_drop_numbers()
        if n:
            print(f"[startup] renumbered drop # for {n} trip(s) to 1..n per trip")
    except Exception as e:  # never block startup over a repair
        print(f"[startup] drop # repair skipped: {e}")
    try:
        fixed = repair_trips_missing_driver()
        if fixed:
            print(f"[startup] gave {len(fixed)} trip(s) their truck's driver: {', '.join(fixed)}")
    except Exception as e:
        print(f"[startup] missing-driver repair skipped: {e}")

    try:
        n = repair_missing_truck_types()
        if n:
            print(f"[startup] gave {n} request(s) their truck's truck type")
    except Exception as e:
        print(f"[startup] missing truck type repair skipped: {e}")

    try:
        out = repair_stale_trip_data()
        if out["wrong_vendor"] or out["pending"]:
            print(f"[startup] removed drivers of another vendor from {out['wrong_vendor']}; "
                  f"cleared old trip data from {len(out['pending'])} Pending request(s)")
    except Exception as e:
        print(f"[startup] stale trip data repair skipped: {e}")

def repair_missing_truck_types():
    """Requests on a truck (allocated or finished) but with no truck type take the truck's type.
    REQ-20261202-036 (Delivered, no truck type) made every save / upload on its truck fail."""
    if LOCAL_MODE:
        n = 0
        trucks = {t["id"]: t.get("truck_type_id") for t in _store["trucks"]}
        for r in _store["truck_requests"]:
            if r.get("assigned_truck_id") and not r.get("truck_type_id") and trucks.get(r["assigned_truck_id"]):
                r["truck_type_id"] = trucks[r["assigned_truck_id"]]
                n += 1
        return n
    return db_x("""UPDATE truck_requests tr JOIN trucks t ON t.id=tr.assigned_truck_id
        SET tr.truck_type_id=t.truck_type_id
        WHERE tr.truck_type_id IS NULL AND t.truck_type_id IS NOT NULL""") or 0

def repair_stale_trip_data():
    """Requests sent back to Pending used to keep their driver, scan links and times. When
    they were allocated again (to another vendor) the old driver still had them - ACTS-00266
    showed in an 11ELEVEN driver's app. (1) Pending requests lose any such leftovers. (2) An
    Allocated trip whose driver belongs to another vendor than the trip loses that driver (and
    a truck of that other vendor) - it goes back to Vendor Truck Assignment for its own vendor.
    Trips already on the road are left alone. Idempotent."""
    if LOCAL_MODE:
        allr = [row2d(x) for x in _store["truck_requests"] if x.get("status_id") in (1, 2)]
    else:
        allr = db_q("SELECT * FROM truck_requests WHERE status_id IN (1,2)")
    pend = [r for r in allr if r.get("status_id") == 1 and any(r.get(k) for k in TRIP_EXEC_FIELDS)]
    _clear_trip_exec(pend, "system: stale trip data")
    groups = {}
    for r in allr:
        if r.get("status_id") == 2 and r.get("driver_account_id") and r.get("vendor_id"):
            groups.setdefault(_trip_key_of(r), []).append(r)
    wrong = []
    for base, rs in groups.items():
        dvid = (_driver_row(rs[0]["driver_account_id"]) or {}).get("vendor_id")
        if dvid is None or all(r.get("vendor_id") == dvid for r in rs):
            continue
        rows = [r for r in _rows_for_base(base) if r.get("status_id") == 2] or rs
        order = [r["id"] for r in _ordered(rows)]
        _clear_trip_exec(rows, "system: driver of another vendor")
        tids = {r.get("assigned_truck_id") for r in rows if r.get("assigned_truck_id")}
        if tids:
            _free_truck_assignment([r["id"] for r in rows], "system: driver of another vendor")
            _restore_drop_order(order)
        if LOCAL_MODE:
            _store["scan_pickup"] = [s for s in _store["scan_pickup"] if s.get("trip_base") != base]
        else:
            db_x("DELETE FROM scan_pickup_items WHERE trip_base=%s", (base,))
        wrong.append(base)
    return {"wrong_vendor": wrong, "pending": [r["id"] for r in pend]}

REPAIR_DRIVER_DAYS = 30

def repair_trips_missing_driver():
    """Trips that got a truck plate on the Masterlist Edit window before the driver-account fix
    were moved to In Transit with no driver, so the driver never saw them in the scanning app
    (e.g. FTL-00245 on MAG 7671). A recent trip that has a truck but no driver, where nothing
    has happened yet (no milestone, no pickup scan), gets its truck's Driver / Fleet account
    and goes back to Allocated - exactly what assigning the driver does. Idempotent."""
    cutoff = (datetime.now(_GMT8) - timedelta(days=REPAIR_DRIVER_DAYS)).strftime("%Y-%m-%d %H:%M:%S")
    if LOCAL_MODE:
        cand = [row2d(x) for x in _store["truck_requests"]
                if x.get("status_id") in (2, 3) and x.get("assigned_truck_id") and x.get("trip_id")]
    else:
        cand = db_q("""SELECT * FROM truck_requests WHERE status_id IN (2,3) AND assigned_truck_id IS NOT NULL
            AND trip_id IS NOT NULL""")
    groups = {}
    for r in cand:
        groups.setdefault(trip_base(r.get("trip_id")), []).append(r)
    fixed = []
    for base, rs in groups.items():
        if any(r.get("driver_account_id") for r in rs):
            continue
        if any(r.get(m) for r in rs for m in MILESTONE_FIELDS) or any(r.get("pickup_scan_closed_at") for r in rs):
            continue
        trucks = {r.get("assigned_truck_id") for r in rs}
        if len(trucks) != 1:
            continue
        when = max(str(r.get("final_call_datetime") or r.get("call_datetime") or "") for r in rs)
        if not when or when.replace("T", " ") < cutoff:
            continue
        did = _truck_driver_account(trucks.pop())
        if not did:
            continue
        dvid = (_driver_row(did) or {}).get("vendor_id")
        if dvid is not None and any(r.get("vendor_id") and r.get("vendor_id") != dvid for r in rs):
            continue   # never give a trip to another vendor's driver
        if _pickup_scans(base):
            continue
        pk = next((r.get("pickup_scan_key") for r in rs if r.get("pickup_scan_key")), None) or secrets.token_hex(16)
        for r in rs:
            vals = {"driver_account_id": did, "status_id": 2, "planned_driver_account_id": None}
            if not r.get("pickup_scan_key"):
                vals["pickup_scan_key"] = pk
            if not r.get("unload_scan_key"):
                vals["unload_scan_key"] = secrets.token_hex(16)
            _write_fields(r, vals, "system: driver repair")
        _ensure_pickup_keys(_rows_for_base(base) or [], "system: driver repair")
        fixed.append(base)
    return fixed

# ---------------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------------

@app.get("/health", tags=["system"])
def health():
    return {"status": "ok", "mode": "local" if LOCAL_MODE else "database"}

@app.get("/api/local-mode")
def local_mode():
    return {"local_mode": LOCAL_MODE}

@app.get("/api/me")
def me(request: Request):
    return row2d(get_user(request))

@app.get("/api/roles")
def list_roles(request: Request):
    get_user(request)
    labels = clean_role_labels((_load_role_visibility_cfg() or {}).get(ROLE_LABELS_KEY))
    roles = [{"value": r, "label": labels.get(r) or ROLE_LABELS_BASE[r], "kind": "base"}
             for r in ("viewer", "normal_user", "admin", "master_admin", "driver_fleet", "new_user")]
    for v in all_vendors():
        name = v.get("name") or ""
        if not name: continue
        role = VENDOR_ROLE_PREFIX + name
        if labels.get(role):
            label = labels[role]
        elif labels.get("vendor"):
            label = f"{labels['vendor']} - {name}"
        else:
            label = role
        roles.append({"value": role, "label": label, "kind": "vendor",
                      "vendor_id": v.get("id")})
    return roles

# ---------------------------------------------------------------------------
# Users
# ---------------------------------------------------------------------------

@app.get("/api/users")
def list_users(request: Request):
    require_admin(request)
    if LOCAL_MODE: return [row2d(u) for u in _store["users"] if u.get("is_active")]
    return db_q("SELECT * FROM users WHERE is_active=1 ORDER BY name")

@app.post("/api/users/{uid}/role")
async def set_role(uid: int, request: Request):
    user = require_master(request)
    body = await request.json()
    role = body.get("role")
    if role not in set(BASE_ROLES) | set(vendor_role_names()): raise HTTPException(400, "Invalid role")
    target = next((u for u in _store["users"] if u["id"] == uid), None) if LOCAL_MODE else db_1("SELECT * FROM users WHERE id=%s", (uid,))
    if not target: raise HTTPException(404, "User not found")
    # A master admin may change their own role (self toggle); only *other*
    # master admins are protected from being downgraded.
    if uid != user["id"] and target["role"] == "master_admin" and role != "master_admin":
        raise HTTPException(403, "Cannot downgrade another master admin")
    ROLE_HIERARCHY = {"viewer": 0, "normal_user": 1, "admin": 2, "master_admin": 3}
    if ROLE_HIERARCHY.get(role, 0) < ROLE_HIERARCHY.get(target["role"], 0):
        if role != "master_admin" or target["role"] != "master_admin":
            pass
    if LOCAL_MODE:
        for u in _store["users"]:
            if u["id"] == uid: u["role"] = role; u["updated_at"] = nows(); return row2d(u)
        raise HTTPException(404, "User not found")
    db_x("UPDATE users SET role=%s WHERE id=%s", (role, uid))
    return db_1("SELECT * FROM users WHERE id=%s", (uid,))

@app.post("/api/users/{uid}/role-admin")
async def set_role_admin(uid: int, request: Request):
    user = require_admin(request)
    body = await request.json()
    role = body.get("role")
    if role not in (set(BASE_ROLES) - {"master_admin"}) | set(vendor_role_names()): raise HTTPException(400, "Invalid role")
    if uid == user["id"]: raise HTTPException(400, "Cannot change your own role")
    target = next((u for u in _store["users"] if u["id"] == uid), None) if LOCAL_MODE else db_1("SELECT * FROM users WHERE id=%s", (uid,))
    if not target: raise HTTPException(404, "User not found")
    if target["role"] == "master_admin": raise HTTPException(403, "Cannot change master admin role")
    if target["role"] == "admin" and role != "admin": raise HTTPException(403, "Cannot downgrade another admin")
    if LOCAL_MODE:
        for u in _store["users"]:
            if u["id"] == uid: u["role"] = role; u["updated_at"] = nows(); return row2d(u)
        raise HTTPException(404, "User not found")
    db_x("UPDATE users SET role=%s WHERE id=%s", (role, uid))
    return db_1("SELECT * FROM users WHERE id=%s", (uid,))

@app.put("/api/users/{uid}")
async def update_user(uid: int, request: Request):
    user = require_admin(request)
    body = await request.json()
    name = (body.get("name") or "").strip()
    if not name: raise HTTPException(400, "Name is required")
    if LOCAL_MODE:
        for u in _store["users"]:
            if u["id"] == uid: u["name"] = name; u["updated_at"] = nows(); return row2d(u)
        raise HTTPException(404, "User not found")
    db_x("UPDATE users SET name=%s WHERE id=%s", (name, uid))
    return db_1("SELECT * FROM users WHERE id=%s", (uid,))

@app.delete("/api/users/{uid}")
async def remove_user(uid: int, request: Request):
    caller = get_user(request)
    caller_role = caller.get("role", "")
    ROLE_HIERARCHY = {"viewer": 0, "normal_user": 1, "admin": 2, "master_admin": 3}
    if LOCAL_MODE:
        target = next((u for u in _store["users"] if u["id"] == uid), None)
    else:
        target = db_1("SELECT * FROM users WHERE id=%s", (uid,))
    if not target: raise HTTPException(404, "User not found")
    target_role = target.get("role", "")
    if caller_role == "admin":
        if ROLE_HIERARCHY.get(target_role, 0) >= ROLE_HIERARCHY["admin"]:
            raise HTTPException(403, "Admin cannot remove another admin or master admin")
    elif caller_role != "master_admin":
        raise HTTPException(403, "Only admin or master admin can remove users")
    if target.get("email") == caller.get("email"):
        raise HTTPException(400, "Cannot remove yourself")
    if LOCAL_MODE:
        _store["users"] = [u for u in _store["users"] if u["id"] != uid]
        return {"ok": True}
    db_x("DELETE FROM users WHERE id=%s", (uid,))
    return {"ok": True}

DEFAULT_ROLE_VISIBILITY = {
    "viewer": ["dashboard", "masterlist", "scan-app", "user-guide"],
    "normal_user": ["dashboard", "new-request", "masterlist", "pending", "scan-app", "user-guide"],
    "admin": ["dashboard", "new-request", "masterlist", "pending", "fleet", "rates", "evaluation", "cost", "foul-trip-review", "trip-utilisation", "library", "users", "vendor-trucks", "scan-app", "user-guide", "guide-vendor", "guide-driver"],
    "master_admin": ["dashboard", "new-request", "masterlist", "pending", "fleet", "rates", "evaluation", "cost", "foul-trip-review", "trip-utilisation", "library", "users", "role-visibility", "page-security", "storage-usage", "chat-alerts", "drive-backup", "vendor-trucks", "scan-app", "user-guide", "guide-vendor", "guide-driver"],
    "driver_fleet": ["scan-app"],
    "new_user": [],
    "_scan_app_v1": True,
    "_role_guides_v1": True,
    "_rv_admin_off_v1": True,
    "_admin_tools_v1": True,
}
# Marker stored with the config: once present, Scanning App is a normal page that a
# master admin can switch on or off per role. Configs saved before the page existed
# get it for every role that could already open the scanning app (everyone but New User).
SCAN_APP_MARKER = "_scan_app_v1"
SECURITY_PAGE = "page-security"
# Admin tool pages: ticked for Master Admin by default; the master admin may tick them for
# other roles on Role Visibility. Their APIs check that the caller's role has the page.
ADMIN_TOOL_PAGES = (SECURITY_PAGE, "storage-usage", "chat-alerts", "drive-backup")
# Marker stored with the config: once present, these pages are ordinary tickable pages.
# Configs saved before then get them added to Master Admin once (they were implied before).
ADMIN_TOOLS_MARKER = "_admin_tools_v1"

def _load_role_visibility_cfg():
    """Stored config dict (pages per role + role_labels) or None when absent."""
    if LOCAL_MODE:
        cfg = _store.get("role_visibility")
    else:
        row = db_1("SELECT config FROM role_visibility WHERE id=1")
        cfg = row.get("config") if row else None
        if isinstance(cfg, str):
            try:
                cfg = json.loads(cfg)
            except Exception:
                return None
    return cfg if isinstance(cfg, dict) else None

def _merge_role_visibility(cfg):
    """Ensure every known role key exists: new_user = no pages, vendors = vendor defaults.
    Reserved keys (role_labels) are kept but never treated as roles."""
    raw = cfg if isinstance(cfg, dict) else {}
    labels = clean_role_labels(raw.get(ROLE_LABELS_KEY))
    upgraded = bool(raw.get(SCAN_APP_MARKER))
    guides_added = bool(raw.get(ROLE_GUIDES_MARKER))
    rv_admin_done = bool(raw.get(RV_ADMIN_MARKER))
    admin_tools_done = bool(raw.get(ADMIN_TOOLS_MARKER))
    out = {k: v for k, v in raw.items() if k not in (ROLE_LABELS_KEY, SCAN_APP_MARKER, ROLE_GUIDES_MARKER, RV_ADMIN_MARKER, ADMIN_TOOLS_MARKER)}
    if not rv_admin_done and isinstance(out.get("admin"), list):
        out["admin"] = [p for p in out["admin"] if p != "role-visibility"]
    out.setdefault("new_user", [])
    if not upgraded:
        for k, v in list(out.items()):
            if k != "new_user" and isinstance(v, list) and SCAN_PAGE not in v:
                out[k] = list(v) + [SCAN_PAGE]
    # Driver/Fleet starts on the Scanning App only; a master admin may widen it.
    out.setdefault(DRIVER_FLEET_ROLE, [SCAN_PAGE])
    live_vendors = set(vendor_role_names())
    for k in [k for k in out if k.startswith(VENDOR_ROLE_PREFIX)]:
        if k not in live_vendors:
            out.pop(k)  # vendor deleted or renamed -> drop the stale role key
    for vr in live_vendors:
        out.setdefault(vr, list(DEFAULT_VENDOR_PAGES))
    # One-time upgrade for configs saved before this release (no marker yet): give the
    # User Guide for All to every role except New User / Driver-Fleet, the vendor /
    # driver guides to Admin, Master Admin and every vendor role, and Driver / Fleet
    # Accounts to roles with Vendor Truck Assignment. The first save by the master
    # admin stores the marker, and from then on nothing is ticked back automatically.
    if not guides_added:
        for k in list(out):
            if k in ("new_user", DRIVER_FLEET_ROLE) or k == ROLE_LABELS_KEY:
                continue
            v = out.get(k)
            if isinstance(v, list) and GUIDE_PAGE not in v:
                out[k] = list(v) + [GUIDE_PAGE]
        for k in list(out):
            v = out.get(k)
            if isinstance(v, list) and (k in ("admin", "master_admin") or k.startswith(VENDOR_ROLE_PREFIX)):
                out[k] = list(v) + [p for p in (VENDOR_GUIDE_PAGE, DRIVER_GUIDE_PAGE) if p not in v]
        # Old configs: Driver / Fleet Accounts rode along with Vendor Truck Assignment.
        for k in list(out):
            if k == "new_user" or k == ROLE_LABELS_KEY:
                continue
            v = out.get(k)
            if isinstance(v, list) and VT_PAGE in v and DA_PAGE not in v:
                out[k] = list(v) + [DA_PAGE]
    # Nothing below adds a page the master admin can tick or untick: once Role
    # Visibility is saved, exactly what was ticked is what each role gets.
    # One-time upgrade: the admin tool pages used to be implied for Master Admin only.
    if not admin_tools_done and isinstance(out.get("master_admin"), list):
        out["master_admin"] = list(out["master_admin"]) + [p for p in ADMIN_TOOL_PAGES if p not in out["master_admin"]]
    if "master_admin" not in out:
        out["master_admin"] = list(DEFAULT_ROLE_VISIBILITY["master_admin"])
    for k in list(out):
        if _admin_tools_barred(k) and isinstance(out.get(k), list):
            out[k] = [p for p in out[k] if p not in ADMIN_TOOL_PAGES]
    for k in list(out):
        out[k] = _fold_da_page(out[k])
    valid = set(BASE_ROLES) | {"vendor"} | live_vendors
    out[ROLE_LABELS_KEY] = {k: v for k, v in labels.items() if k in valid}
    return out

@app.get("/api/role-visibility")
def get_role_visibility(request: Request):
    get_user(request)
    cfg = _load_role_visibility_cfg()
    return _merge_role_visibility(DEFAULT_ROLE_VISIBILITY if cfg is None else cfg)

@app.put("/api/role-visibility")
async def set_role_visibility(request: Request):
    require_master(request)
    body = await request.json()
    if not isinstance(body, dict): raise HTTPException(400, "Invalid config")
    valid_roles = set(BASE_ROLES) | {"vendor"} | set(vendor_role_names())
    labels_in = body.pop(ROLE_LABELS_KEY, None)
    if labels_in is not None:
        if not isinstance(labels_in, dict): raise HTTPException(400, "Invalid role labels")
        if any(not isinstance(v, str) for v in labels_in.values()): raise HTTPException(400, "Invalid role labels")
        for role in labels_in:
            if role not in valid_roles: raise HTTPException(400, f"Invalid role: {role}")
    for role, pages in body.items():
        if role not in valid_roles: raise HTTPException(400, f"Invalid role: {role}")
        if not isinstance(pages, list): raise HTTPException(400, f"Invalid pages for {role}")
    # labels submitted -> cleaned; omitted -> keep the names already stored
    if labels_in is None:
        prev = _load_role_visibility_cfg() or {}
        labels = clean_role_labels(prev.get(ROLE_LABELS_KEY))
    else:
        labels = clean_role_labels(labels_in)
    expanded = {}
    vendor_keys = [VENDOR_ROLE_PREFIX + (v.get("name") or "") for v in all_vendors()]
    for role, pages in body.items():
        if role == "vendor":
            for vk in vendor_keys: expanded[vk] = list(pages)
        else:
            expanded[role] = list(pages)
    for role in list(expanded):
        expanded[role] = _fold_da_page(expanded[role])
    for role in list(expanded):
        if _admin_tools_barred(role) and isinstance(expanded.get(role), list):
            expanded[role] = [p for p in expanded[role] if p not in ADMIN_TOOL_PAGES]
    expanded[ROLE_LABELS_KEY] = labels
    expanded.setdefault(DRIVER_FLEET_ROLE, [SCAN_PAGE])
    expanded[SCAN_APP_MARKER] = True
    expanded[ROLE_GUIDES_MARKER] = True
    expanded[RV_ADMIN_MARKER] = True
    expanded[ADMIN_TOOLS_MARKER] = True
    if LOCAL_MODE:
        _store["role_visibility"] = expanded
        return {"ok": True}
    existing = db_1("SELECT id FROM role_visibility WHERE id=1")
    config_json = json.dumps(expanded)
    if existing:
        db_x("UPDATE role_visibility SET config=%s WHERE id=1", (config_json,))
    else:
        db_x("INSERT INTO role_visibility (id, config) VALUES (1, %s)", (config_json,))
    return {"ok": True}

# ---------------------------------------------------------------------------
# Master data: Ports, Accounts, Departments, Packaging, Statuses, Truck Types
# ---------------------------------------------------------------------------

def _as_active(v, default=True):
    """Truthy 'Active' flag from JSON (true/false, 1/0, "yes"/"no"); missing -> default."""
    if v is None or v == "": return default
    if isinstance(v, str): return v.strip().lower() in ("1", "true", "yes", "y", "on", "active")
    return bool(v)

def _account_is_active(acc_id):
    """True / False for an account id, None when it does not exist."""
    if LOCAL_MODE:
        a = next((x for x in _store["accounts"] if x["id"] == acc_id), None)
        return None if a is None else _as_active(a.get("is_active"))
    a = db_1("SELECT is_active FROM accounts WHERE id=%s", (acc_id,))
    return None if a is None else _as_active(a.get("is_active"))

# Optional port contact / receiving-hours fields (V43). Receiving hours are "HH:MM" (24h).
# City (V51) is required: a new port must have one, and an edit cannot blank it.
PORT_EXTRA_FIELDS = ["city", "contact_pic_name", "contact_pic_number", "receiving_from", "receiving_to"]
_HHMM_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")

def _clean_port_extras(body, partial=False):
    """Validated optional port fields from a request body. With partial=True only the
    keys present in the body are returned (for edits)."""
    out = {}
    labels = {"receiving_from": "Receiving Hours From", "receiving_to": "Receiving Hours To"}
    for f in PORT_EXTRA_FIELDS:
        if partial and f not in body: continue
        v = body.get(f)
        v = "" if v is None else str(v).strip()
        if f in labels and v:
            if re.match(r"^\d:[0-5]\d$", v): v = "0" + v
            if not _HHMM_RE.match(v): raise HTTPException(400, labels[f] + " must be a time in HH:MM format (e.g. 08:00)")
        if f == "city":
            if not v: raise HTTPException(400, "City is required")
            if len(v) > 100: raise HTTPException(400, "City is too long (max 100 characters)")
        if f == "contact_pic_name" and len(v) > 255: raise HTTPException(400, "Contact PIC Name is too long")
        if f == "contact_pic_number" and len(v) > 64: raise HTTPException(400, "Contact PIC Number is too long")
        out[f] = v
    return out

for _tbl, _fields, _label in [
    ("ports", ["name", "code", "location", "latitude", "longitude"] + PORT_EXTRA_FIELDS, "ports"),
    ("accounts", ["name", "code"], "accounts"),
    ("departments", ["name", "code"], "departments"),
    ("packaging_types", ["name", "code", "description"], "packaging-types"),
    ("truck_statuses", ["name", "code", "color"], "truck-statuses"),
]:
    def _make_list(t=_tbl):
        def _fn(request: Request):
            if LOCAL_MODE: return [row2d(x) for x in _store[t]]
            if t == "accounts":   # Active and Inactive accounts (Master Library groups them; New Request shows only active)
                rows = db_q("SELECT * FROM accounts ORDER BY name")
                for x in rows: x["is_active"] = _as_active(x.get("is_active"))
                return rows
            return db_q(f"SELECT * FROM {t} WHERE is_active=1 ORDER BY name")
        return _fn
    def _make_create(t=_tbl, flds=_fields):
        async def _fn(request: Request):
            user = require_admin(request)
            body = await request.json()
            vals = {}
            for f in flds:
                v = body.get(f)
                if isinstance(v, str): v = v.strip()
                if f in ("latitude", "longitude"):
                    vals[f] = float(v) if v not in (None, "", "None") else None
                else:
                    vals[f] = v if v not in (None, "", "None") else ""
            if not all(vals.get(f) for f in flds[:2]): raise HTTPException(400, "Name and code required")
            if t == "accounts":
                vals["is_active"] = _as_active(body.get("is_active"))
            if t == "ports":
                vals.update(_clean_port_extras(body))
                vals["updated_by"] = user.get("name") or user.get("email") or ""
                vals["updated_at"] = nows()
            if LOCAL_MODE:
                code = vals.get("code", "")
                for x in _store[t]:
                    if x.get("code") == code: raise HTTPException(400, "Code exists")
                i = nid(t)
                rec = {"id": i, **vals, "is_active": vals.get("is_active", True), "created_at": nows()}
                _store[t].append(rec)
                return rec
            code = vals.get("code", "")
            if t == "accounts":
                # Inactive accounts are real records (old requests use them), so never replace one.
                ex = db_1("SELECT id, is_active FROM accounts WHERE code=%s", (code,))
                if ex: raise HTTPException(400, "Code exists" + ("" if _as_active(ex.get("is_active")) else " (on an inactive account)"))
            existing = db_1(f"SELECT id FROM {t} WHERE code=%s AND is_active=1", (code,))
            if existing: raise HTTPException(400, "Code exists")
            if t != "accounts": db_x(f"DELETE FROM {t} WHERE code=%s AND is_active=0", (code,))
            # Column names come only from this fixed list (never from the request body).
            keys = [k for k in (*flds, "is_active", "updated_by", "updated_at") if k in vals]
            cols = ", ".join(keys)
            phs = ", ".join(["%s"] * len(keys))
            i = db_i(f"INSERT INTO {t} ({cols}) VALUES ({phs})", tuple(vals[f] for f in keys))
            rec = db_1(f"SELECT * FROM {t} WHERE id=%s", (i,))
            if t == "accounts" and rec: rec["is_active"] = _as_active(rec.get("is_active"))
            return rec
        return _fn
    def _make_delete(t=_tbl):
        def _fn(tid: int, request: Request):
            require_admin(request)
            if LOCAL_MODE:
                _store[t] = [x for x in _store[t] if x["id"] != tid]
                if t == "truck_types":
                    _store["truck_type_capacities"] = [c for c in _store["truck_type_capacities"] if c["truck_type_id"] != tid]
                return {"ok": True}
            existing = db_1(f"SELECT id FROM {t} WHERE id=%s" + ("" if t == "accounts" else " AND is_active=1"), (tid,))
            if not existing: raise HTTPException(404, "Not found")
            try:
                db_x(f"DELETE FROM {t} WHERE id=%s", (tid,))
            except Exception as e:
                if "foreign key constraint" in str(e).lower():
                    raise HTTPException(400, "Cannot delete: this record is referenced by existing records. Remove dependent records first.")
                raise
            return {"ok": True}
        return _fn

    app.add_api_route(f"/api/{_label}", _make_list(), methods=["GET"])
    app.add_api_route(f"/api/{_label}", _make_create(), methods=["POST"])
    app.add_api_route(f"/api/{_label}/{{tid}}", _make_delete(), methods=["DELETE"])

# Explicit PUT routes for master library items
@app.put("/api/ports/{port_id}")
async def update_port(port_id: int, request: Request):
    user = require_admin(request)
    body = await request.json()
    upd = {f: body[f] for f in ("name", "code", "location", "latitude", "longitude") if f in body}
    for f in ("name", "code"):
        if f in upd:
            upd[f] = str(upd[f] or "").strip()
            if not upd[f]: raise HTTPException(400, "Name and code required")
    upd.update(_clean_port_extras(body, partial=True))
    upd["updated_by"] = user.get("name") or user.get("email") or ""
    upd["updated_at"] = nows()
    if LOCAL_MODE:
        for x in _store["ports"]:
            if x["id"] == port_id:
                if "code" in upd and any(o["id"] != port_id and o.get("code") == upd["code"] for o in _store["ports"]):
                    raise HTTPException(400, "Code exists")
                x.update(upd)
                return row2d(x)
        raise HTTPException(404, "Not found")
    if not db_1("SELECT id FROM ports WHERE id=%s", (port_id,)): raise HTTPException(404, "Not found")
    if "code" in upd and db_1("SELECT id FROM ports WHERE code=%s AND id<>%s AND is_active=1", (upd["code"], port_id)):
        raise HTTPException(400, "Code exists")
    cols = [k for k in ("name", "code", "location", "latitude", "longitude", *PORT_EXTRA_FIELDS,
                        "updated_by", "updated_at") if k in upd]   # fixed column names only
    db_x("UPDATE ports SET " + ", ".join(k + "=%s" for k in cols) + " WHERE id=%s",
         tuple(upd[k] for k in cols) + (port_id,))
    return db_1("SELECT * FROM ports WHERE id=%s", (port_id,))

@app.put("/api/accounts/{account_id}")
async def update_account(account_id: int, request: Request):
    require_admin(request)
    body = await request.json()
    upd = {}
    for f in ("name", "code"):
        if f in body:
            upd[f] = str(body[f] or "").strip()
            if not upd[f]: raise HTTPException(400, "Name and code required")
    if "is_active" in body: upd["is_active"] = _as_active(body.get("is_active"))
    if LOCAL_MODE:
        for x in _store["accounts"]:
            if x["id"] == account_id:
                if "code" in upd and any(o["id"] != account_id and o.get("code") == upd["code"] for o in _store["accounts"]):
                    raise HTTPException(400, "Code exists")
                x.update(upd)
                return row2d(x)
        raise HTTPException(404, "Not found")
    if not db_1("SELECT id FROM accounts WHERE id=%s", (account_id,)): raise HTTPException(404, "Not found")
    if "code" in upd and db_1("SELECT id FROM accounts WHERE code=%s AND id<>%s", (upd["code"], account_id)):
        raise HTTPException(400, "Code exists")
    cols = [k for k in ("name", "code", "is_active") if k in upd]   # fixed column names only
    if cols:
        db_x("UPDATE accounts SET " + ", ".join(k + "=%s" for k in cols) + " WHERE id=%s",
             tuple(upd[k] for k in cols) + (account_id,))
    rec = db_1("SELECT * FROM accounts WHERE id=%s", (account_id,))
    rec["is_active"] = _as_active(rec.get("is_active"))
    return rec

@app.put("/api/departments/{dept_id}")
async def update_dept(dept_id: int, request: Request):
    require_admin(request)
    body = await request.json()
    if LOCAL_MODE:
        for x in _store["departments"]:
            if x["id"] == dept_id:
                for f in ("name", "code"):
                    if f in body: x[f] = body[f]
                return row2d(x)
        raise HTTPException(404, "Not found")
    sets, params = [], []
    for f in ("name", "code"):
        if f in body: sets.append(f"{f}=%s"); params.append(body[f])
    if sets: params.append(dept_id); db_x(f"UPDATE departments SET {','.join(sets)} WHERE id=%s", tuple(params))
    return db_1("SELECT * FROM departments WHERE id=%s", (dept_id,))

@app.put("/api/packaging-types/{pt_id}")
async def update_pkg(pt_id: int, request: Request):
    require_admin(request)
    body = await request.json()
    if LOCAL_MODE:
        for x in _store["packaging_types"]:
            if x["id"] == pt_id:
                for f in ("name", "code", "description"):
                    if f in body: x[f] = body[f]
                return row2d(x)
        raise HTTPException(404, "Not found")
    sets, params = [], []
    for f in ("name", "code", "description"):
        if f in body: sets.append(f"{f}=%s"); params.append(body[f])
    if sets: params.append(pt_id); db_x(f"UPDATE packaging_types SET {','.join(sets)} WHERE id=%s", tuple(params))
    return db_1("SELECT * FROM packaging_types WHERE id=%s", (pt_id,))

@app.put("/api/truck-statuses/{st_id}")
async def update_status(st_id: int, request: Request):
    require_admin(request)
    body = await request.json()
    if LOCAL_MODE:
        for x in _store["truck_statuses"]:
            if x["id"] == st_id:
                for f in ("name", "code", "color"):
                    if f in body: x[f] = body[f]
                return row2d(x)
        raise HTTPException(404, "Not found")
    sets, params = [], []
    for f in ("name", "code", "color"):
        if f in body: sets.append(f"{f}=%s"); params.append(body[f])
    if sets: params.append(st_id); db_x(f"UPDATE truck_statuses SET {','.join(sets)} WHERE id=%s", tuple(params))
    return db_1("SELECT * FROM truck_statuses WHERE id=%s", (st_id,))

# Vendors
def _rename_role_label(cfg, old_role, new_role):
    """Follow a vendor role rename/delete inside the stored role_labels map."""
    labels = cfg.get(ROLE_LABELS_KEY)
    if not isinstance(labels, dict) or old_role not in labels:
        return False
    if new_role:
        labels[new_role] = labels.pop(old_role)
    else:
        labels.pop(old_role)
    return True

def _sync_vendor_role(old_role, new_role=None):
    """Vendor renamed (new_role set) or deleted (new_role None): keep users and
    the stored role-visibility config in step with the vendor list."""
    if LOCAL_MODE:
        for u in _store.get("users", []):
            if u.get("role") == old_role:
                u["role"] = new_role or "new_user"
        cfg = _store.get("role_visibility")
        if isinstance(cfg, dict):
            if old_role in cfg:
                if new_role:
                    cfg[new_role] = cfg.pop(old_role)
                else:
                    cfg.pop(old_role)
            _rename_role_label(cfg, old_role, new_role)
        return
    if new_role:
        db_x("UPDATE users SET role=%s WHERE role=%s", (new_role, old_role))
    else:
        db_x("UPDATE users SET role=%s WHERE role=%s", ("new_user", old_role))
    row = db_1("SELECT config FROM role_visibility WHERE id=1")
    if row and row.get("config"):
        try:
            cfg = json.loads(row["config"]) if isinstance(row["config"], str) else dict(row["config"])
        except Exception:
            return
        changed = False
        if old_role in cfg:
            if new_role:
                cfg[new_role] = cfg.pop(old_role)
            else:
                cfg.pop(old_role)
            changed = True
        if _rename_role_label(cfg, old_role, new_role):
            changed = True
        if changed:
            db_x("UPDATE role_visibility SET config=%s WHERE id=1", (json.dumps(cfg),))

@app.get("/api/vendors")
def list_vendors(request: Request):
    get_user(request)
    if LOCAL_MODE: return [row2d(v) for v in _store["vendors"]]
    return db_q("SELECT * FROM vendors WHERE is_active=1 ORDER BY name")

@app.post("/api/vendors")
async def create_vendor(request: Request):
    require_admin(request)
    body = await request.json()
    name = body.get("name", "").strip()
    contact_person = body.get("contact_person", "").strip()
    phone = body.get("phone", "").strip()
    email = body.get("email", "").strip()
    address = body.get("address", "").strip()
    if not name: raise HTTPException(400, "Name required")
    if LOCAL_MODE:
        for v in _store["vendors"]:
            if v.get("name","").lower() == name.lower(): raise HTTPException(400, "Vendor exists")
        vid = nid("vendors")
        v = {"id": vid, "name": name, "contact_person": contact_person, "phone": phone, "email": email, "address": address, "is_active": True, "created_at": nows()}
        _store["vendors"].append(v)
        return v
    vid = db_i("INSERT INTO vendors (name,contact_person,phone,email,address) VALUES (%s,%s,%s,%s,%s)", (name, contact_person, phone, email, address))
    return db_1("SELECT * FROM vendors WHERE id=%s", (vid,))

@app.put("/api/vendors/{vid}")
async def update_vendor(vid: int, request: Request):
    require_admin(request)
    body = await request.json()
    if "name" in body:
        new_name = (body.get("name") or "").strip()
        if not new_name: raise HTTPException(400, "Name required")
        if LOCAL_MODE:
            if any(v["id"] != vid and (v.get("name") or "").strip().lower() == new_name.lower()
                   for v in _store["vendors"]):
                raise HTTPException(400, "Vendor exists")
        elif db_1("SELECT id FROM vendors WHERE LOWER(name)=LOWER(%s) AND is_active=1 AND id!=%s", (new_name, vid)):
            raise HTTPException(400, "Vendor exists")
    if LOCAL_MODE:
        for v in _store["vendors"]:
            if v["id"] == vid:
                old_name = (v.get("name") or "").strip()
                for f in ("name", "contact_person", "phone", "email", "address"):
                    if f in body: v[f] = body[f]
                new_name = (v.get("name") or "").strip()
                if new_name and new_name != old_name:
                    _sync_vendor_role(VENDOR_ROLE_PREFIX + old_name, VENDOR_ROLE_PREFIX + new_name)
                return row2d(v)
        raise HTTPException(404, "Not found")
    old = db_1("SELECT name FROM vendors WHERE id=%s", (vid,))
    old_name = ((old or {}).get("name") or "").strip() if old else ""
    sets, params = [], []
    for f in ("name", "contact_person", "phone", "email", "address"):
        if f in body: sets.append(f"{f}=%s"); params.append(body[f])
    if sets: params.append(vid); db_x(f"UPDATE vendors SET {','.join(sets)} WHERE id=%s", tuple(params))
    new_name = ((body.get("name") or "").strip() if "name" in body else old_name)
    if old_name and new_name and new_name != old_name:
        _sync_vendor_role(VENDOR_ROLE_PREFIX + old_name, VENDOR_ROLE_PREFIX + new_name)
    return db_1("SELECT * FROM vendors WHERE id=%s", (vid,))

@app.delete("/api/vendors/{vid}")
def delete_vendor(vid: int, request: Request):
    require_admin(request)
    if LOCAL_MODE:
        v = next((x for x in _store["vendors"] if x["id"] == vid), None)
        _store["vendors"] = [x for x in _store["vendors"] if x["id"] != vid]
        if v:
            _sync_vendor_role(VENDOR_ROLE_PREFIX + (v.get("name") or "").strip())
        return {"ok": True}
    old = db_1("SELECT name FROM vendors WHERE id=%s", (vid,))
    db_x("UPDATE vendors SET is_active=0 WHERE id=%s", (vid,))
    if old and (old.get("name") or "").strip():
        _sync_vendor_role(VENDOR_ROLE_PREFIX + old["name"].strip())
    return {"ok": True}

# Truck Types with capacities
@app.get("/api/truck-types")
def list_tt(request: Request):
    if LOCAL_MODE:
        types = [row2d(t) for t in _store["truck_types"]]
        for tt in types:
            tt["capacities"] = [{**row2d(c), "packaging_type_name": next((p["name"] for p in _store["packaging_types"] if p["id"] == c["packaging_type_id"]), "")} for c in _store["truck_type_capacities"] if c["truck_type_id"] == tt["id"]]
        return types
    types = db_q("SELECT * FROM truck_types WHERE is_active=1 ORDER BY name")
    for tt in types:
        tt["capacities"] = db_q("SELECT c.*, pt.name as packaging_type_name FROM truck_type_capacities c JOIN packaging_types pt ON c.packaging_type_id=pt.id WHERE c.truck_type_id=%s", (tt["id"],))
    return types

@app.post("/api/truck-types")
async def create_tt(request: Request):
    require_admin(request)
    body = await request.json()
    name = body.get("name", "").strip()
    code = body.get("code", "").strip()
    if not name or not code: raise HTTPException(400, "Name and code required")
    caps = body.get("capacities", [])
    if LOCAL_MODE:
        for t in _store["truck_types"]:
            if t["code"] == code: raise HTTPException(400, "Code exists")
        tid = nid("truck_types")
        tt = {"id": tid, "name": name, "code": code, "max_capacity_kg": body.get("max_capacity_kg", 0), "max_capacity_cbm": body.get("max_capacity_cbm", 0), "max_capacity_units": body.get("max_capacity_units"), "is_active": True, "created_at": nows()}
        _store["truck_types"].append(tt)
        for c in caps:
            cid = nid("truck_type_capacities")
            _store["truck_type_capacities"].append({"id": cid, "truck_type_id": tid, "packaging_type_id": c["packaging_type_id"], "max_quantity": c.get("max_quantity", 0), "created_at": nows()})
        return tt
    existing_tt = db_1("SELECT id FROM truck_types WHERE code=%s AND is_active=1", (code,))
    if existing_tt: raise HTTPException(400, "Code exists")
    db_x("DELETE FROM truck_types WHERE code=%s AND is_active=0", (code,))
    tid = db_i("INSERT INTO truck_types (name,code,max_capacity_kg,max_capacity_cbm,max_capacity_units) VALUES (%s,%s,%s,%s,%s)", (name, code, body.get("max_capacity_kg", 0), body.get("max_capacity_cbm", 0), body.get("max_capacity_units")))
    for c in caps:
        db_x("INSERT INTO truck_type_capacities (truck_type_id,packaging_type_id,max_quantity) VALUES (%s,%s,%s)", (tid, c["packaging_type_id"], c.get("max_quantity", 0)))
    return db_1("SELECT * FROM truck_types WHERE id=%s", (tid,))

@app.put("/api/truck-types/{tt_id}")
async def update_tt(tt_id: int, request: Request):
    require_admin(request)
    body = await request.json()
    name = body.get("name", "").strip()
    code = body.get("code", "").strip()
    caps = body.get("capacities", None)
    if LOCAL_MODE:
        for t in _store["truck_types"]:
            if t["id"] == tt_id:
                if name: t["name"] = name
                if code: t["code"] = code
                if "max_capacity_kg" in body: t["max_capacity_kg"] = body["max_capacity_kg"]
                if "max_capacity_cbm" in body: t["max_capacity_cbm"] = body["max_capacity_cbm"]
                if "max_capacity_units" in body:
                    mu = body["max_capacity_units"]
                    t["max_capacity_units"] = None if mu in ("", None) else mu
                if caps is not None:
                    _store["truck_type_capacities"] = [c for c in _store["truck_type_capacities"] if c["truck_type_id"] != tt_id]
                    for c in caps:
                        cid = nid("truck_type_capacities")
                        _store["truck_type_capacities"].append({"id": cid, "truck_type_id": tt_id, "packaging_type_id": c["packaging_type_id"], "max_quantity": c.get("max_quantity", 0), "created_at": nows()})
                return row2d(t)
        raise HTTPException(404, "Not found")
    sets, params = [], []
    for f in ("name", "code", "max_capacity_kg", "max_capacity_cbm", "max_capacity_units"):
        if f in body:
            val = body[f]
            if f == "max_capacity_units" and val in ("", None):
                val = None
            elif isinstance(val, str):
                val = val.strip()
            sets.append(f"{f}=%s")
            params.append(val)
    if sets:
        params.append(tt_id)
        db_x(f"UPDATE truck_types SET {','.join(sets)} WHERE id=%s", tuple(params))
    if caps is not None:
        db_x("DELETE FROM truck_type_capacities WHERE truck_type_id=%s", (tt_id,))
        for c in caps:
            db_x("INSERT INTO truck_type_capacities (truck_type_id,packaging_type_id,max_quantity) VALUES (%s,%s,%s)", (tt_id, c["packaging_type_id"], c.get("max_quantity", 0)))
    return db_1("SELECT * FROM truck_types WHERE id=%s", (tt_id,))

@app.delete("/api/truck-types/{tt_id}")
def delete_tt(tt_id: int, request: Request):
    require_admin(request)
    if LOCAL_MODE:
        _store["truck_types"] = [t for t in _store["truck_types"] if t["id"] != tt_id]
        _store["truck_type_capacities"] = [c for c in _store["truck_type_capacities"] if c["truck_type_id"] != tt_id]
        return {"ok": True}
    db_x("DELETE FROM truck_type_capacities WHERE truck_type_id=%s", (tt_id,))
    db_x("DELETE FROM truck_types WHERE id=%s", (tt_id,))
    return {"ok": True}

# ---------------------------------------------------------------------------
# Trucks (Fleet)
# ---------------------------------------------------------------------------

TRUCKS_RECONCILE_SQL = """UPDATE trucks SET status='available'
    WHERE is_active=1 AND status='assigned'
    AND NOT EXISTS (SELECT 1 FROM truck_requests r WHERE r.assigned_truck_id=trucks.id AND r.status_id NOT IN (4,5,7))"""

# --- A Driver / Fleet account follows its truck (V52) -------------------------------
# One account per truck plate #, created after the truck. The account's driver name, phone
# and vendor are always the truck's (set on Fleet Management -> Edit truck); they are never
# typed on the account itself.
CONTACT_FIELDS = ("driver_name", "driver_phone")

def _blank(v):
    return not str(v or "").strip()

def _sync_driver_contacts():
    """Copy each truck's driver name, phone and vendor onto its Driver / Fleet account."""
    if LOCAL_MODE:
        trucks = {t["id"]: t for t in _store["trucks"]}
        for a in _store.get("driver_accounts", []):
            t = trucks.get(a.get("truck_id"))
            if not t:
                continue
            for f in CONTACT_FIELDS:
                a[f] = str(t.get(f) or "").strip() or None
            if t.get("vendor_id"):
                a["vendor_id"] = t.get("vendor_id")
        return
    try:
        db_x("""UPDATE driver_accounts da JOIN trucks t ON da.truck_id=t.id
            SET da.driver_name=NULLIF(TRIM(COALESCE(t.driver_name,'')),''),
                da.driver_phone=NULLIF(TRIM(COALESCE(t.driver_phone,'')),''),
                da.vendor_id=COALESCE(t.vendor_id, da.vendor_id)
            WHERE NOT (da.driver_name <=> NULLIF(TRIM(COALESCE(t.driver_name,'')),''))
               OR NOT (da.driver_phone <=> NULLIF(TRIM(COALESCE(t.driver_phone,'')),''))
               OR (t.vendor_id IS NOT NULL AND NOT (da.vendor_id <=> t.vendor_id))""")
    except Exception as e:
        print(f"[fleet] driver contact sync skipped: {e}")

def _truck_account(tid, other_than=None):
    """The Driver / Fleet account already on this truck (one per plate #), if any."""
    if not tid:
        return None
    if LOCAL_MODE:
        return next((a for a in _store.get("driver_accounts", [])
                     if a.get("truck_id") == tid and a.get("id") != other_than), None)
    if other_than:
        return db_1("SELECT id, username FROM driver_accounts WHERE truck_id=%s AND id<>%s LIMIT 1", (tid, other_than))
    return db_1("SELECT id, username FROM driver_accounts WHERE truck_id=%s LIMIT 1", (tid,))

def build_trucks_query(scope_vid=None, status=None, available=None):
    q = """SELECT t.*, tt.name as truck_type_name, v.name as vendor_name,
        (SELECT COUNT(DISTINCT truck_request_id) FROM truck_request_history WHERE truck_id=t.id AND status_id IN (4,5,7)) as history_count
        FROM trucks t LEFT JOIN truck_types tt ON t.truck_type_id=tt.id
        LEFT JOIN vendors v ON t.vendor_id=v.id"""
    w, p = ["WHERE t.is_active=1"], []
    if scope_vid is not None: w.append("AND t.vendor_id=%s"); p.append(scope_vid)
    if status: w.append("AND t.status=%s"); p.append(status)
    if available is not None: w.append("AND t.is_available=%s"); p.append(int(available))
    return f"{q} {' '.join(w)} ORDER BY t.plate_number", tuple(p)

@app.get("/api/trucks")
def list_trucks(request: Request, status: Optional[str] = None, available: Optional[int] = None):
    scope_vid, _ = vendor_scope(request)
    _sync_driver_contacts()
    if LOCAL_MODE:
        trucks = [row2d(t) for t in _store["trucks"]]
        for t in trucks:
            t["truck_type_name"] = next((tt["name"] for tt in _store["truck_types"] if tt["id"] == t["truck_type_id"]), "")
            t["vendor_name"] = next((v["name"] for v in _store["vendors"] if v["id"] == t.get("vendor_id")), "")
            active_reqs = [r for r in _store["truck_requests"] if r.get("assigned_truck_id") == t["id"] and r.get("status_id") not in (4, 5, 7)]
            if t.get("status") == "assigned" and not active_reqs:
                t["status"] = "available"
                for st in _store["trucks"]:
                    if st["id"] == t["id"]:
                        st["status"] = "available"
                        break
            t["current_requests"] = [{"id": r["id"], "request_number": r["request_number"], "status_id": r["status_id"],
                "trip_id": r.get("trip_id"), "drop_sequence": r.get("drop_sequence"),
                "status_name": next((s["name"] for s in _store["truck_statuses"] if s["id"] == r.get("status_id")), ""),
                "origin_port_name": next((p["name"] for p in _store["ports"] if p["id"] == r.get("origin_port_id")), ""),
                "destination_port_name": next((p["name"] for p in _store["ports"] if p["id"] == r.get("destination_port_id")), "")} for r in active_reqs]
            hist = [h for h in _store["truck_request_history"] if h["truck_id"] == t["id"] and h.get("status_id") in (4, 5, 7)]
            t["history_count"] = len({h["truck_request_id"] for h in hist})
        if status: trucks = [t for t in trucks if t["status"] == status]
        if available is not None:
            want = bool(int(available))
            trucks = [t for t in trucks if bool(t.get("is_available", True)) == want]
        if scope_vid is not None: trucks = [t for t in trucks if t.get("vendor_id") == scope_vid]
        return trucks
    try:
        db_x(TRUCKS_RECONCILE_SQL)
    except Exception as e:
        print(f"[fleet] status reconcile skipped: {e}")
    sql, params = build_trucks_query(scope_vid, status, available)
    trucks = db_q(sql, params)
    for t in trucks:
        t["current_requests"] = db_q("""SELECT tr.id, tr.request_number, tr.status_id, ts.name as status_name,
            tr.trip_id, tr.drop_sequence, po.name as origin_port_name, pd.name as destination_port_name
            FROM truck_requests tr LEFT JOIN truck_statuses ts ON tr.status_id=ts.id
            LEFT JOIN ports po ON tr.origin_port_id=po.id LEFT JOIN ports pd ON tr.destination_port_id=pd.id
            WHERE tr.assigned_truck_id=%s AND tr.status_id NOT IN (4,5,7)""", (t["id"],))
    return trucks

@app.post("/api/trucks")
async def create_truck(request: Request):
    user = require_page_unlock(request, FLEET_PAGE)
    is_admin = user.get("role") in ("master_admin", "admin")
    forced_vendor = None
    if not is_admin:
        _u, forced_vendor = require_vendor(request)
    body = await request.json()
    plate = " ".join(str(body.get("plate_number") or "").split()).upper()
    ttid = body.get("truck_type_id")
    vendor_id = forced_vendor if forced_vendor is not None else body.get("vendor_id")
    dname = str(body.get("driver_name") or "").strip()
    dphone = str(body.get("driver_phone") or "").strip()
    if not plate or not ttid: raise HTTPException(400, "Plate and type required")
    if LOCAL_MODE:
        same = _plate_matches(plate)
        if same:
            raise HTTPException(400, f"Plate {same[0].get('plate_number')} is already in Fleet Management")
        tid = nid("trucks")
        truck = {"id": tid, "plate_number": plate, "truck_type_id": ttid, "vendor_id": vendor_id, "driver_name": dname, "driver_phone": dphone, "status": "available", "is_active": True, "is_available": True, "created_at": nows(), "updated_at": nows()}
        _store["trucks"].append(truck)
        return truck
    same = _plate_matches(plate)
    live = next((t for t in same if t.get("is_active", 1) not in (0, False)), None)
    if live:
        raise HTTPException(400, f"Plate {live.get('plate_number')} is already in Fleet Management")
    if same:
        # A deleted truck keeps its row (its past trips point to it) and the plate is unique,
        # so adding the plate again brings that truck back with the new details.
        old = next((t for t in same if t.get("plate_number") == plate), same[0])
        if old.get("plate_number") != plate and db_1("SELECT id FROM trucks WHERE plate_number=%s AND id<>%s", (plate, old["id"])):
            plate = old.get("plate_number")
        db_x("""UPDATE trucks SET plate_number=%s, truck_type_id=%s, vendor_id=%s, driver_name=%s, driver_phone=%s,
            status='available', is_available=1, is_active=1 WHERE id=%s""",
             (plate, ttid, vendor_id, dname, dphone, old["id"]))
        out = db_1("SELECT * FROM trucks WHERE id=%s", (old["id"],))
        out["reactivated"] = True
        return out
    tid = db_i("INSERT INTO trucks (plate_number,truck_type_id,vendor_id,driver_name,driver_phone) VALUES (%s,%s,%s,%s,%s)", (plate, ttid, vendor_id, dname, dphone))
    return db_1("SELECT * FROM trucks WHERE id=%s", (tid,))

def _plate_key(p):
    """A plate # compared without spaces / dashes and case: 'CBA 2100' = 'CBA2100' = 'cba-2100'."""
    return re.sub(r"[\s\-]+", "", str(p or "")).upper()

def _plate_matches(plate, other_than=None):
    """Trucks (deleted ones too in the database) whose plate # is the same as this one."""
    k = _plate_key(plate)
    if LOCAL_MODE:
        return [t for t in _store["trucks"] if _plate_key(t.get("plate_number")) == k and t["id"] != other_than]
    rows = db_q("""SELECT id, plate_number, is_active FROM trucks
        WHERE REPLACE(REPLACE(REPLACE(UPPER(plate_number),' ',''),'-',''),'\\t','')=%s""", (k,))
    return [r for r in rows if r["id"] != other_than]

@app.put("/api/trucks/{tid}")
async def update_truck(tid: int, request: Request):
    user = require_page_unlock(request, FLEET_PAGE)
    is_admin = user.get("role") in ("master_admin", "admin")
    forced_vendor = None
    if not is_admin:
        _u, forced_vendor = require_vendor(request)
        if LOCAL_MODE:
            own = next((t for t in _store["trucks"] if t["id"] == tid), None)
        else:
            own = db_1("SELECT vendor_id FROM trucks WHERE id=%s", (tid,))
        if not own or own.get("vendor_id") != forced_vendor:
            raise HTTPException(403, "Not your vendor's truck")
    body = await request.json()
    if forced_vendor is not None:
        body["vendor_id"] = forced_vendor
    if "plate_number" in body:
        body["plate_number"] = " ".join(str(body.get("plate_number") or "").split()).upper()
        if not body["plate_number"]:
            raise HTTPException(400, "Plate number is required")
        same = _plate_matches(body["plate_number"], other_than=tid)
        if any(t.get("is_active", 1) not in (0, False) for t in same):
            raise HTTPException(400, f"Plate {body['plate_number']} is already in Fleet Management")
        if same:
            raise HTTPException(400, f"Plate {body['plate_number']} belongs to a deleted truck - use Add Truck with this "
                                     "plate to bring that truck back (its past trips stay with it)")
    for f in CONTACT_FIELDS:
        if f in body:
            body[f] = str(body.get(f) or "").strip()
    if LOCAL_MODE:
        prev = next((dict(t) for t in _store["trucks"] if t["id"] == tid), None)
    else:
        prev = db_1("SELECT driver_name, driver_phone FROM trucks WHERE id=%s", (tid,))
    if not prev:
        raise HTTPException(404, "Not found")
    out = _update_truck_core(tid, body, request)
    _sync_driver_contacts()   # its Driver / Fleet account takes the new name / phone / vendor
    if LOCAL_MODE:
        return row2d(next((t for t in _store["trucks"] if t["id"] == tid), out))
    return db_1("SELECT * FROM trucks WHERE id=%s", (tid,)) or out

def _update_truck_core(tid, body, request):
    if LOCAL_MODE:
        for t in _store["trucks"]:
            if t["id"] == tid:
                old_status = t.get("status")
                for k in ("plate_number", "truck_type_id", "vendor_id", "driver_name", "driver_phone", "status", "is_available"):
                    if k in body: t[k] = body[k]
                t["updated_at"] = nows()
                if "status" in body and old_status == "assigned" and body.get("status") != "assigned":
                    pending_id = next((s["id"] for s in _store["truck_statuses"] if s["name"] == "Pending"), None)
                    if pending_id:
                        # Only Allocated requests the driver has not started go back to Pending
                        # (never trips on the road or finished ones), and without their driver.
                        for r in _store["truck_requests"]:
                            if r.get("assigned_truck_id") == tid and r.get("status_id") == 2 \
                                    and not any(r.get(m) for m in MILESTONE_FIELDS) and not r.get("pickup_scan_closed_at"):
                                _clear_trip_exec([row2d(r)], request.headers.get("X-Forwarded-Email", "") or None)
                                _log_status(r["id"], r.get("status_id"), pending_id, "Fleet Management: truck status changed",
                                            request.headers.get("X-Forwarded-Email", ""))
                                r["status_id"] = pending_id
                                r["assigned_truck_id"] = None
                                r["updated_by"] = request.headers.get("X-Forwarded-Email", "")
                                r["updated_at"] = nows()
                                if not any(pa.get("truck_request_id") == r["id"] and pa.get("is_accepted") is None for pa in _store["pending_allocations"]):
                                    _store["pending_allocations"].append({"id": nid("pending_allocations"), "truck_request_id": r["id"], "suggested_truck_id": None, "suggestion_reason": "Reverted to pending", "is_accepted": None, "allocated_by": None, "allocated_at": None, "created_at": nows()})
                return row2d(t)
        raise HTTPException(404, "Not found")
    if "status" in body:
        cur = db_1("SELECT status FROM trucks WHERE id=%s", (tid,))
        old_status = cur.get("status") if cur else None
    sets, params = [], []
    for k in ("plate_number", "truck_type_id", "vendor_id", "driver_name", "driver_phone", "status", "is_available"):
        if k in body: sets.append(f"{k}=%s"); params.append(body[k])
    if not sets: raise HTTPException(400, "Nothing to update")
    params.append(tid)
    db_x(f"UPDATE trucks SET {','.join(sets)} WHERE id=%s", tuple(params))
    if "status" in body and old_status == "assigned" and body.get("status") != "assigned":
        pending_st = db_1("SELECT id FROM truck_statuses WHERE name='Pending'")
        if pending_st:
            email = request.headers.get("X-Forwarded-Email", "")
            # Only Allocated requests the driver has not started go back to Pending (never trips
            # on the road or finished ones), and without their driver / scan links.
            back = [r for r in db_q("SELECT * FROM truck_requests WHERE assigned_truck_id=%s AND status_id=2", (tid,))
                    if not any(r.get(m) for m in MILESTONE_FIELDS) and not r.get("pickup_scan_closed_at")]
            _clear_trip_exec(back, email or None)
            for r in back:
                db_x("UPDATE truck_requests SET status_id=%s, assigned_truck_id=NULL, updated_by=%s, updated_at=NOW() WHERE id=%s",
                     (pending_st["id"], email, r["id"]))
                _log_status(r["id"], r.get("status_id"), pending_st["id"], "Fleet Management: truck status changed", email)
            db_i("""INSERT INTO pending_allocations (truck_request_id, suggestion_reason)
                SELECT tr.id, 'Reverted to pending' FROM truck_requests tr
                WHERE tr.status_id=%s AND NOT EXISTS (
                    SELECT 1 FROM pending_allocations pa WHERE pa.truck_request_id=tr.id AND pa.is_accepted IS NULL)""",
                 (pending_st["id"],))
    return db_1("SELECT * FROM trucks WHERE id=%s", (tid,))

@app.delete("/api/trucks/{tid}")
def delete_truck(tid: int, request: Request):
    user = require_page_unlock(request, FLEET_PAGE)
    if user.get("role") not in ("master_admin", "admin"):
        _u, vid = require_vendor(request)
        own = next((t for t in _store["trucks"] if t["id"] == tid), None) if LOCAL_MODE else db_1("SELECT vendor_id FROM trucks WHERE id=%s", (tid,))
        if not own or own.get("vendor_id") != vid:
            raise HTTPException(403, "Not your vendor's truck")
    acct = _truck_account(tid)
    if acct:
        raise HTTPException(400, f"This truck has a Driver / Fleet account ({acct.get('username')}). "
                                 "Delete the account first - an account cannot exist without its truck.")
    if LOCAL_MODE:
        _store["trucks"] = [t for t in _store["trucks"] if t["id"] != tid]
        return {"ok": True}
    db_x("UPDATE trucks SET is_active=0 WHERE id=%s", (tid,))
    return {"ok": True}

@app.get("/api/trucks/{tid}/history")
def truck_history(tid: int, request: Request):
    get_user(request)
    if LOCAL_MODE:
        rows = [h for h in _store["truck_request_history"] if h["truck_id"] == tid and h.get("status_id") in (4, 5, 7)]
        seen, hist = set(), []
        for h in sorted(rows, key=lambda x: x.get("archived_at", ""), reverse=True):
            if h["truck_request_id"] in seen:
                continue
            seen.add(h["truck_request_id"])
            h = dict(h)
            h["origin_port_name"] = next((p["name"] for p in _store["ports"] if p["id"] == h.get("origin_port_id")), "")
            h["destination_port_name"] = next((p["name"] for p in _store["ports"] if p["id"] == h.get("destination_port_id")), "")
            h["status_name"] = next((s["name"] for s in _store["truck_statuses"] if s["id"] == h.get("status_id")), "")
            h["status_color"] = next((s.get("color") for s in _store["truck_statuses"] if s["id"] == h.get("status_id")), "")
            h["account_name"] = next((a["name"] for a in _store["accounts"] if a["id"] == h.get("account_id")), "")
            h["department_name"] = next((d["name"] for d in _store["departments"] if d["id"] == h.get("department_id")), "")
            updater = next((u for u in _store["users"] if u.get("email") == h.get("updated_by")), None)
            h["updated_by_name"] = updater.get("name", "") if updater else (h.get("updated_by") or "")
            hist.append(h)
        return hist
    return db_q("""SELECT h.*, po.name as origin_port_name, pd.name as destination_port_name,
        ts.name as status_name, ts.color as status_color,
        a.name as account_name, d.name as department_name,
        uu.name as updated_by_name, h.updated_by as updated_by_email
        FROM truck_request_history h
        LEFT JOIN ports po ON h.origin_port_id=po.id LEFT JOIN ports pd ON h.destination_port_id=pd.id
        LEFT JOIN truck_statuses ts ON h.status_id=ts.id
        LEFT JOIN accounts a ON h.account_id=a.id
        LEFT JOIN departments d ON h.department_id=d.id
        LEFT JOIN users uu ON h.updated_by=uu.email
        WHERE h.truck_id=%s AND h.status_id IN (4,5,7)
        AND h.archived_at = (SELECT MAX(h2.archived_at) FROM truck_request_history h2
            WHERE h2.truck_id=h.truck_id AND h2.truck_request_id=h.truck_request_id)
        ORDER BY h.archived_at DESC""", (tid,))

def archive_truck_requests(truck_id, email="system"):
    truck_reqs = [r for r in _store["truck_requests"] if r.get("assigned_truck_id") == truck_id] if LOCAL_MODE else \
        db_q("""SELECT id, request_number, status_id, drop_sequence, trip_id, account_id,
            assigned_truck_id FROM truck_requests WHERE assigned_truck_id=%s""", (truck_id,))
    trip_by_id = {}
    for r in truck_reqs:
        tid = resolve_trip_id(r, truck_reqs)
        if tid:
            trip_by_id[r["id"]] = tid
            if LOCAL_MODE and r.get("status_id") in (2, 3, 4, 5, 7) and not r.get("trip_id"):
                r["trip_id"] = tid
            elif not LOCAL_MODE and not r.get("trip_id") and r.get("status_id") in (4, 5, 7):
                db_x("UPDATE truck_requests SET trip_id=%s WHERE id=%s AND trip_id IS NULL", (tid, r["id"]))
    if LOCAL_MODE:
        existing = {(h["truck_id"], h["truck_request_id"]) for h in _store["truck_request_history"]}
        for r in _store["truck_requests"]:
            if r.get("assigned_truck_id") == truck_id and r.get("status_id") in (4, 5, 7):
                if (truck_id, r["id"]) in existing:
                    continue
                if not r.get("truck_type_id"):
                    r["truck_type_id"] = next((t.get("truck_type_id") for t in _store["trucks"] if t["id"] == truck_id), None)
                _store["truck_request_history"].append({
                    "id": nid("truck_request_history"), "truck_id": truck_id,
                    "truck_request_id": r["id"], "request_number": r.get("request_number", ""),
                    "requestor_name": r.get("requestor_name", ""), "requestor_email": r.get("requestor_email", ""),
                    "origin_port_id": r.get("origin_port_id"), "destination_port_id": r.get("destination_port_id"),
                    "truck_type_id": r.get("truck_type_id"), "quantity": r.get("quantity", 0),
                    "weight_kg": r.get("weight_kg", 0), "volume_cbm": r.get("volume_cbm", 0),
                    "status_id": r.get("status_id"), "pickup_datetime": r.get("pickup_datetime"),
                    "call_datetime": r.get("call_datetime"),
                    "final_call_datetime": r.get("final_call_datetime"),
                    "trip_id": trip_by_id.get(r["id"]), "drop_sequence": r.get("drop_sequence"),
                    "account_id": r.get("account_id"), "department_id": r.get("department_id"),
                    "updated_by": r.get("updated_by") or email,
                    "archived_at": nows(), "archived_by": email})
        return
    reqs = db_q("""SELECT id,request_number,requestor_name,requestor_email,origin_port_id,destination_port_id,
        truck_type_id,quantity,weight_kg,volume_cbm,status_id,pickup_datetime,call_datetime,
        final_call_datetime,drop_sequence,trip_id,account_id,department_id,updated_by
        FROM truck_requests WHERE assigned_truck_id=%s AND status_id IN (4,5,7)""", (truck_id,))
    truck_tt = None
    for r in reqs:
        if db_1("SELECT id FROM truck_request_history WHERE truck_id=%s AND truck_request_id=%s", (truck_id, r["id"])):
            continue
        tt = r.get("truck_type_id")
        if not tt:
            # A request finished without a truck type (REQ-20261202-036) made every later save
            # on its truck fail ("Column 'truck_type_id' cannot be null"): use the truck's type.
            if truck_tt is None:
                t = db_1("SELECT truck_type_id FROM trucks WHERE id=%s", (truck_id,))
                truck_tt = (t or {}).get("truck_type_id") or 0
            tt = truck_tt or None
            if tt:
                db_x("UPDATE truck_requests SET truck_type_id=%s WHERE id=%s AND truck_type_id IS NULL", (tt, r["id"]))
        try:
            db_i("""INSERT INTO truck_request_history (truck_id,truck_request_id,request_number,requestor_name,requestor_email,
                origin_port_id,destination_port_id,truck_type_id,quantity,weight_kg,volume_cbm,status_id,pickup_datetime,
                call_datetime,final_call_datetime,trip_id,drop_sequence,account_id,department_id,updated_by,archived_by)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                (truck_id, r["id"], r["request_number"], r.get("requestor_name") or "", r.get("requestor_email") or "",
                 r["origin_port_id"], r["destination_port_id"], tt, r.get("quantity") or 0, r.get("weight_kg") or 0,
                 r.get("volume_cbm") or 0, r["status_id"], r["pickup_datetime"], r.get("call_datetime"),
                 r.get("final_call_datetime"),
                 trip_by_id.get(r["id"]) or r.get("trip_id"), r.get("drop_sequence"), r.get("account_id"), r.get("department_id"),
                 r.get("updated_by") or email, email))
        except Exception as e:
            # The archive is a copy for the truck's history page: one bad row must never block
            # saving a request, uploading a file or finishing a trip.
            print(f"[archive] truck {truck_id} request {r.get('request_number')} not archived: {e}")

# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------

@app.get("/api/dashboard")
def dashboard(request: Request, final_call_from: Optional[str] = None, final_call_to: Optional[str] = None,
    account_id: Optional[int] = None, department_id: Optional[int] = None,
    status_id: Optional[int] = None, origin_port_id: Optional[int] = None,
    destination_port_id: Optional[int] = None, mawb: Optional[str] = None,
    list_status_id: Optional[int] = None):
    """Summary counts plus the request list. list_status_id (a clicked summary tile)
    narrows only the list - the counts keep showing every status."""
    scope_vid, _ = vendor_scope(request)
    list_limit = 1000 if list_status_id else 50
    if LOCAL_MODE:
        reqs = _store["truck_requests"]
        flt = []
        for r in reqs:
            if account_id and r.get("account_id") != account_id: continue
            if department_id and r.get("department_id") != department_id: continue
            if status_id and r.get("status_id") != status_id: continue
            if origin_port_id and r.get("origin_port_id") != origin_port_id: continue
            if destination_port_id and r.get("destination_port_id") != destination_port_id: continue
            if mawb:
                m = mawb.lower()
                if m not in ((r.get("international_mawb") or "") + " " + (r.get("domestic_mawb") or "")).lower(): continue
            fc = str(r.get("final_call_datetime") or r.get("call_datetime") or "")[:10]
            if final_call_from and (not fc or fc < final_call_from): continue
            if final_call_to and (not fc or fc > final_call_to): continue
            flt.append(r)
        if scope_vid is not None:
            flt = [r for r in flt if _owned_by_vendor(r, scope_vid)]
        trucks = _store["trucks"]
        if scope_vid is not None:
            trucks = [t for t in trucks if t.get("vendor_id") == scope_vid]
        tc = sum(r.get("actual_cost", 0) or 0 for r in flt)
        listed = [r for r in flt if not list_status_id or r.get("status_id") == list_status_id]
        recent = [row2d(r) for r in listed][-list_limit:][::-1]
        for r in recent:
            r["account_name"] = next((a["name"] for a in _store["accounts"] if a["id"] == r.get("account_id")), "")
            r["department_name"] = next((d["name"] for d in _store["departments"] if d["id"] == r.get("department_id")), "")
            r["origin_port_name"] = next((p["name"] for p in _store["ports"] if p["id"] == r.get("origin_port_id")), "")
            r["destination_port_name"] = next((p["name"] for p in _store["ports"] if p["id"] == r.get("destination_port_id")), "")
            r["status_name"] = next((s["name"] for s in _store["truck_statuses"] if s["id"] == r.get("status_id")), "")
            r["status_color"] = next((s["color"] for s in _store["truck_statuses"] if s["id"] == r.get("status_id")), "")
            r["packaging_type_name"] = next((p["name"] for p in _store["packaging_types"] if p["id"] == r.get("packaging_type_id")), "")
            r["quantity"] = r.get("quantity") or 0
            r["requestor_name"] = r.get("requestor_name", "")
        return {
            "total_requests": len(flt),
            "pending_allocation": sum(1 for r in flt if r.get("status_id") == 1),
            "allocated": sum(1 for r in flt if r.get("status_id") == 2),
            "in_transit": sum(1 for r in flt if r.get("status_id") == 3),
            "delivered": sum(1 for r in flt if r.get("status_id") == 4),
            "cancelled": sum(1 for r in flt if r.get("status_id") == 5),
            "foul_trip": sum(1 for r in flt if r.get("status_id") == 7),
            "total_cost": tc,
            "total_trucks": len(trucks),
            "available_trucks": sum(1 for t in trucks if t.get("status") == "available"),
            "busy_trucks": sum(1 for t in trucks if t.get("status") == "busy"),
            "recent_requests": recent,
            "list_status_id": list_status_id,
            "list_total": len(listed),
        }
    wh, pa = [], []
    if scope_vid is not None: wh.append("tr.vendor_id=%s"); pa.append(scope_vid)
    if account_id: wh.append("tr.account_id=%s"); pa.append(account_id)
    if department_id: wh.append("tr.department_id=%s"); pa.append(department_id)
    if status_id: wh.append("tr.status_id=%s"); pa.append(status_id)
    if origin_port_id: wh.append("tr.origin_port_id=%s"); pa.append(origin_port_id)
    if destination_port_id: wh.append("tr.destination_port_id=%s"); pa.append(destination_port_id)
    if mawb: wh.append("(tr.international_mawb LIKE %s OR tr.domestic_mawb LIKE %s)"); pa.extend([f"%{mawb}%", f"%{mawb}%"])
    if final_call_from: wh.append("DATE(COALESCE(tr.final_call_datetime, tr.call_datetime))>=%s"); pa.append(final_call_from)
    if final_call_to: wh.append("DATE(COALESCE(tr.final_call_datetime, tr.call_datetime))<=%s"); pa.append(final_call_to)
    ws = (" WHERE " + " AND ".join(wh)) if wh else ""
    stats = db_1(f"""SELECT COUNT(*) as total_requests,
        SUM(CASE WHEN status_id=1 THEN 1 ELSE 0 END) as pending_allocation,
        SUM(CASE WHEN status_id=2 THEN 1 ELSE 0 END) as allocated,
        SUM(CASE WHEN status_id=3 THEN 1 ELSE 0 END) as in_transit,
        SUM(CASE WHEN status_id=4 THEN 1 ELSE 0 END) as delivered,
        SUM(CASE WHEN status_id=5 THEN 1 ELSE 0 END) as cancelled,
        SUM(CASE WHEN status_id=7 THEN 1 ELSE 0 END) as foul_trip,
        COALESCE(SUM(actual_cost),0) as total_cost FROM truck_requests tr{ws}""", tuple(pa))
    if scope_vid is not None:
        ts = db_1("""SELECT COUNT(*) as total_trucks,
            SUM(CASE WHEN status='available' THEN 1 ELSE 0 END) as available_trucks,
            SUM(CASE WHEN status='busy' THEN 1 ELSE 0 END) as busy_trucks
            FROM trucks WHERE is_active=1 AND vendor_id=%s""", (scope_vid,))
    else:
        ts = db_1("""SELECT COUNT(*) as total_trucks,
            SUM(CASE WHEN status='available' THEN 1 ELSE 0 END) as available_trucks,
            SUM(CASE WHEN status='busy' THEN 1 ELSE 0 END) as busy_trucks FROM trucks WHERE is_active=1""")
    lwh, lpa = list(wh), list(pa)
    if list_status_id:
        lwh.append("tr.status_id=%s"); lpa.append(list_status_id)
    lws = (" WHERE " + " AND ".join(lwh)) if lwh else ""
    lcount = db_1(f"SELECT COUNT(*) as c FROM truck_requests tr{lws}", tuple(lpa)) or {}
    recent = db_q(f"""SELECT tr.*, a.name as account_name, d.name as department_name,
        po.name as origin_port_name, pd.name as destination_port_name,
        ts.name as status_name, ts.color as status_color,
        pt.name as packaging_type_name
        FROM truck_requests tr LEFT JOIN accounts a ON tr.account_id=a.id
        LEFT JOIN departments d ON tr.department_id=d.id
        LEFT JOIN ports po ON tr.origin_port_id=po.id LEFT JOIN ports pd ON tr.destination_port_id=pd.id
        LEFT JOIN truck_statuses ts ON tr.status_id=ts.id
        LEFT JOIN packaging_types pt ON tr.packaging_type_id=pt.id
        {lws} ORDER BY tr.created_at DESC LIMIT %s""", tuple(lpa) + (list_limit,))
    for r in recent:
        r["quantity"] = r.get("quantity") or 0
        r["requestor_name"] = r.get("requestor_name", "")
    return {**(stats or {}), **(ts or {}), "recent_requests": recent,
            "list_status_id": list_status_id, "list_total": int(lcount.get("c") or 0)}

# ---------------------------------------------------------------------------
# Capacity Conversion: one base packaging unit, per-type factors, utilisation
# ---------------------------------------------------------------------------

CAPACITY_CONVERSION_DEFAULT = {"base_packaging_type_id": None, "factors": {}}

def load_capacity_conversion():
    """Stored conversion config: base packaging unit + factors (base units per 1 unit of that type)."""
    if LOCAL_MODE:
        cfg = _store.get("capacity_conversion")
        if not cfg: return dict(CAPACITY_CONVERSION_DEFAULT)
        return {"base_packaging_type_id": cfg.get("base_packaging_type_id"),
                "factors": dict(cfg.get("factors") or {})}
    row = db_1("SELECT config FROM capacity_conversion WHERE id=1")
    cfg = row.get("config") if row else None
    if not cfg: return dict(CAPACITY_CONVERSION_DEFAULT)
    if isinstance(cfg, str):
        import json as _json
        try: cfg = _json.loads(cfg)
        except Exception: cfg = None
    if not isinstance(cfg, dict): return dict(CAPACITY_CONVERSION_DEFAULT)
    return {"base_packaging_type_id": cfg.get("base_packaging_type_id"),
            "factors": {str(k): v for k, v in (cfg.get("factors") or {}).items()}}

def save_capacity_conversion(cfg):
    import json as _json
    clean = {"base_packaging_type_id": cfg.get("base_packaging_type_id"),
             "factors": {str(k): v for k, v in (cfg.get("factors") or {}).items()}}
    if LOCAL_MODE:
        _store["capacity_conversion"] = clean
        return clean
    db_x("REPLACE INTO capacity_conversion (id, config) VALUES (1, %s)", (_json.dumps(clean),))
    return clean

def conversion_factor(cfg, pkg_id):
    if not pkg_id: return 1.0
    try: return float((cfg.get("factors") or {}).get(str(pkg_id), 1.0))
    except (TypeError, ValueError): return 1.0

def to_base_units(qty, pkg_id, cfg=None):
    """Quantity expressed in the base packaging unit, using the conversion factors."""
    if cfg is None: cfg = load_capacity_conversion()
    try: q = float(qty or 0)
    except (TypeError, ValueError): q = 0.0
    return q * conversion_factor(cfg, pkg_id)

def utilisation_pct(units, capacity):
    try: cap = float(capacity or 0)
    except (TypeError, ValueError): cap = 0.0
    if cap <= 0: return None
    return round(units / cap * 100, 1)

def utilisation_tier(pct):
    if pct is None: return None
    if pct < 70: return "red"
    if pct <= 85: return "yellow"
    return "green"

@app.get("/api/capacity-conversion")
def get_capacity_conversion(request: Request):
    return load_capacity_conversion()

@app.put("/api/capacity-conversion")
async def put_capacity_conversion(request: Request):
    require_admin(request)
    body = await request.json()
    base = body.get("base_packaging_type_id")
    if base in ("", 0, "0"): base = None
    if base is not None:
        try: base = int(base)
        except (TypeError, ValueError): raise HTTPException(400, "base_packaging_type_id must be an integer")
        if LOCAL_MODE:
            if not any(p["id"] == base for p in _store["packaging_types"]): raise HTTPException(400, "Unknown packaging type")
        elif not db_1("SELECT id FROM packaging_types WHERE id=%s", (base,)):
            raise HTTPException(400, "Unknown packaging type")
    raw = body.get("factors") or {}
    if not isinstance(raw, dict): raise HTTPException(400, "factors must be an object")
    factors = {}
    for k, v in raw.items():
        try: fid = int(k)
        except (TypeError, ValueError): raise HTTPException(400, "Factor keys must be packaging type ids")
        try: fv = float(v)
        except (TypeError, ValueError): raise HTTPException(400, "Factor values must be numbers")
        if fv < 0: raise HTTPException(400, "Factors cannot be negative")
        factors[fid] = fv
    if base is not None:
        factors[base] = 1.0
    return save_capacity_conversion({"base_packaging_type_id": base, "factors": factors})

@app.get("/api/trip-utilisation")
def trip_utilisation(request: Request, final_from: Optional[str] = None, final_to: Optional[str] = None,
    department_id: Optional[str] = None, origin_port_id: Optional[str] = None,
    vendor_id: Optional[str] = None, truck_type_id: Optional[str] = None,
    origin_city: Optional[str] = None):
    """Delivered trips with their utilisation. Dropdown filters take several values (comma
    separated); origin_city takes city keys as origin_city_key gives them ('city:manila')."""
    require_page_unlock(request, "trip-utilisation")
    require_admin(request)
    cfg = load_capacity_conversion()
    f_dept, f_org = _id_list(department_id), _id_list(origin_port_id)
    f_ven, f_tt = _id_list(vendor_id), _id_list(truck_type_id)
    f_city = {c.strip().lower() for c in str(origin_city or "").split("|") if c.strip()}
    department_id = origin_port_id = vendor_id = truck_type_id = None   # filtered below, in one place
    if LOCAL_MODE:
        rows = []
        for r in _store["truck_requests"]:
            # Final Call is optional: a trip without one is matched on its Initial Call (TBC).
            if not r.get("trip_id"): continue
            rows.append({**row2d(r)})
    else:
        wh = ["tr.trip_id IS NOT NULL"]
        pa = []
        if final_from: wh.append("DATE(COALESCE(tr.final_call_datetime, tr.call_datetime))>=%s"); pa.append(final_from)
        if final_to: wh.append("DATE(COALESCE(tr.final_call_datetime, tr.call_datetime))<=%s"); pa.append(final_to)
        if department_id: wh.append("tr.department_id=%s"); pa.append(department_id)
        if origin_port_id: wh.append("tr.origin_port_id=%s"); pa.append(origin_port_id)
        if truck_type_id: wh.append("tr.truck_type_id=%s"); pa.append(truck_type_id)
        if vendor_id: wh.append("COALESCE(tr.vendor_id, tk.vendor_id)=%s"); pa.append(vendor_id)
        rows = db_q(f"""SELECT tr.id, tr.request_number, tr.trip_id, tr.quantity, tr.initial_quantity,
            tr.revised_qty_src, tr.unload_scan_closed_at,
            (SELECT MAX(mf.id_count) FROM request_manifests mf WHERE mf.truck_request_id=tr.id) AS mf_count,
            (SELECT COUNT(*) FROM scan_unload_items si WHERE si.request_id=tr.id) AS unload_scan_count,
            tr.packaging_type_id, tr.truck_type_id, tr.origin_port_id, tr.department_id, tr.status_id,
            COALESCE(tr.vendor_id, tk.vendor_id) as vendor_id, tr.final_call_datetime, tr.call_datetime,
            po.name as origin_port_name, po.city as origin_city, d.name as department_name,
            tr.destination_port_id, pd.name as destination_port_name, tr.drop_sequence, tr.account_id,
            a.name as account_name, pt.name as packaging_type_name, tr.international_mawb, tr.domestic_mawb, tr.fid,
            tt.name as truck_type_name, tt.max_capacity_units, v.name as vendor_name
            FROM truck_requests tr
            LEFT JOIN trucks tk ON tr.assigned_truck_id=tk.id
            LEFT JOIN ports po ON tr.origin_port_id=po.id
            LEFT JOIN ports pd ON tr.destination_port_id=pd.id
            LEFT JOIN accounts a ON tr.account_id=a.id
            LEFT JOIN packaging_types pt ON tr.packaging_type_id=pt.id
            LEFT JOIN departments d ON tr.department_id=d.id
            LEFT JOIN truck_types tt ON tr.truck_type_id=tt.id
            LEFT JOIN vendors v ON COALESCE(tr.vendor_id, tk.vendor_id)=v.id
            WHERE {' AND '.join(wh)}""", tuple(pa))
    if LOCAL_MODE:
        kept = []
        for r in rows:
            if final_from and (str(r.get("final_call_datetime") or r.get("call_datetime") or "")[:10]) < final_from: continue
            if final_to and (str(r.get("final_call_datetime") or r.get("call_datetime") or "")[:10]) > final_to: continue
            if department_id and r.get("department_id") != department_id: continue
            if origin_port_id and r.get("origin_port_id") != origin_port_id: continue
            if truck_type_id and r.get("truck_type_id") != truck_type_id: continue
            truck = next((t for t in _store["trucks"] if t["id"] == r.get("assigned_truck_id")), None)
            vid = r.get("vendor_id") or (truck.get("vendor_id") if truck else None)
            if vendor_id and vid != vendor_id: continue
            r["vendor_id"] = vid
            r["vendor_name"] = next((v["name"] for v in _store["vendors"] if v["id"] == vid), "")
            r["origin_port_name"] = next((p["name"] for p in _store["ports"] if p["id"] == r.get("origin_port_id")), "")
            r["origin_city"] = next((p.get("city") for p in _store["ports"] if p["id"] == r.get("origin_port_id")), None)
            r["destination_port_name"] = next((p["name"] for p in _store["ports"] if p["id"] == r.get("destination_port_id")), "")
            r["account_name"] = next((a["name"] for a in _store["accounts"] if a["id"] == r.get("account_id")), "")
            r["packaging_type_name"] = next((p["name"] for p in _store["packaging_types"] if p["id"] == r.get("packaging_type_id")), "")
            r["department_name"] = next((d["name"] for d in _store["departments"] if d["id"] == r.get("department_id")), "")
            tt = next((t for t in _store["truck_types"] if t["id"] == r.get("truck_type_id")), None)
            r["truck_type_name"] = tt["name"] if tt else ""
            r["max_capacity_units"] = tt.get("max_capacity_units") if tt else None
            kept.append(r)
        rows = kept
        for r in rows:
            mf = next((m for m in _store["manifests"] if m.get("truck_request_id") == r["id"]), None)
            r["mf_count"] = (len(mf.get("ids") or []) if mf.get("ids") is not None else mf.get("id_count")) if mf else None
            r["unload_scan_count"] = sum(1 for x in _store["scan_unload"] if x.get("request_id") == r["id"])
    # Dropdown filters (several values each)
    rows = [r for r in rows
            if (not f_dept or r.get("department_id") in f_dept)
            and (not f_org or r.get("origin_port_id") in f_org)
            and (not f_tt or r.get("truck_type_id") in f_tt)
            and (not f_ven or r.get("vendor_id") in f_ven)
            and (not f_city or origin_city_key(r.get("origin_city"), r.get("origin_port_id")) in f_city)]
    for r in rows:
        # Revised = the same Revised Qty as the Masterlist (manifest / unloading / typed Qty).
        r["manifest"] = {"id_count": r.get("mf_count") or 0} if r.get("mf_count") is not None else None
        r["revised_qty"] = _revised_qty(r)
    groups = {}
    for r in rows:
        base = trip_base(r.get("trip_id") or "")
        if not base: continue
        g = groups.setdefault(base, {"base": base, "members": []})
        g["members"].append(r)
    trips = []
    for base, g in groups.items():
        # Trip Utilisation reviews Delivered requests only; drops that are still
        # open (or cancelled / foul) are left out of the figures.
        everyone = [m for m in g["members"] if m.get("status_id") not in (5,)]
        members = [m for m in g["members"] if m.get("status_id") == 4]
        if not members:
            continue
        status_label = ("Delivered" if len(members) == len(everyone)
                        else f"Delivered {len(members)} of {len(everyone)} drops")
        tt_name = next((m.get("truck_type_name") for m in members if m.get("truck_type_name")), "")
        cap = next((m.get("max_capacity_units") for m in members if m.get("max_capacity_units") is not None), None)
        initial_units = sum(to_base_units(m.get("initial_quantity") if m.get("initial_quantity") is not None else m.get("quantity"),
                                          m.get("packaging_type_id"), cfg) for m in members)
        revised_units = sum(to_base_units(m.get("revised_qty"), m.get("packaging_type_id"), cfg) for m in members)
        init_pct = utilisation_pct(initial_units, cap)
        rev_pct = utilisation_pct(revised_units, cap)
        trips.append({
            "trip_id": base,
            "status_name": status_label,
            "trip_ids": sorted({m.get("trip_id") for m in members if m.get("trip_id")}),
            "final_call_datetime": max((str(m.get("final_call_datetime") or "") for m in members), default=""),
            # Shown (marked TBC) when the trip has no Final Call yet.
            "call_datetime": min((str(m.get("call_datetime")) for m in members if m.get("call_datetime")), default=""),
            "request_count": len(members),
            "vendor_name": next((m.get("vendor_name") for m in members if m.get("vendor_name")), ""),
            "origin_port_name": next((m.get("origin_port_name") for m in members if m.get("origin_port_name")), ""),
            # Origin city (the port's city; a port with no city shows its own name).
            "origin_city": " / ".join(dict.fromkeys(
                (str(m.get("origin_city") or "").strip() or m.get("origin_port_name") or "") for m in members)) or "",
            "origin_city_keys": sorted({origin_city_key(m.get("origin_city"), m.get("origin_port_id")) for m in members}),
            # Destination ports: requests going to the same port count once.
            "destination_count": len({m.get("destination_port_id") for m in members if m.get("destination_port_id")}),
            "department_name": next((m.get("department_name") for m in members if m.get("department_name")), ""),
            "truck_type_name": tt_name,
            # Load details (pop-up on the Trip ID): one line per delivered request, in drop order.
            "loads": [{"request_number": m.get("request_number"), "trip_id": m.get("trip_id"),
                       "drop_sequence": m.get("drop_sequence"),
                       "account_name": m.get("account_name") or "", "department_name": m.get("department_name") or "",
                       "origin_port_name": m.get("origin_port_name") or "",
                       "destination_port_name": m.get("destination_port_name") or "",
                       "packaging_type_name": m.get("packaging_type_name") or "",
                       "international_mawb": m.get("international_mawb") or "", "domestic_mawb": m.get("domestic_mawb") or "",
                       "fid": m.get("fid") or "",
                       "initial_qty": m.get("initial_quantity") if m.get("initial_quantity") is not None else m.get("quantity"),
                       "revised_qty": m.get("revised_qty"),
                       "initial_units": round(to_base_units(m.get("initial_quantity") if m.get("initial_quantity") is not None else m.get("quantity"), m.get("packaging_type_id"), cfg), 3),
                       "revised_units": round(to_base_units(m.get("revised_qty"), m.get("packaging_type_id"), cfg), 3)}
                      for m in sorted(members, key=lambda x: (x.get("drop_sequence") is None, x.get("drop_sequence") or 0, x.get("id") or 0))],
            "max_capacity_units": cap,
            "initial_units": round(initial_units, 3),
            "revised_units": round(revised_units, 3),
            "initial_utilisation": init_pct,
            "revised_utilisation": rev_pct,
            "initial_tier": utilisation_tier(init_pct),
            "revised_tier": utilisation_tier(rev_pct),
        })
    trips.sort(key=lambda t: (t["final_call_datetime"] or t["call_datetime"]).replace("T", " "), reverse=True)
    return trips

# ---------------------------------------------------------------------------
# Truck Requests
# ---------------------------------------------------------------------------

REVISED_SRC_LABEL = {"manual": "quantity entered", "manifest": "manifest IDs", "unload": "unloading scan",
                     "unload_count": "unloading bag count (entered by the driver)"}

def _revised_qty_and_source(r):
    """Revised Qty and where it comes from. The latest of these sets it:
      - the Qty typed in New Request / Edit (revised_qty_src = 'manual'),
      - a manifest upload (number of unique IDs; 'manifest'),
      - the end of the unloading scan (bags unloaded; 'unload').
    Each event writes revised_qty_src, so a Qty typed after a manifest upload or
    after unloading overrides them, and a later manifest / unloading overrides a
    typed Qty. Requests from before this rule (no source recorded) use: completed
    unloading scan, else manifest IDs, else the Qty."""
    src = r.get("revised_qty_src")
    q = r.get("quantity") or 0
    m = r.get("manifest")
    closed = bool(r.get("unload_scan_closed_at"))
    ucnt = int(r.get("unload_scan_count") or 0)
    mcnt = int((m or {}).get("id_count") or 0) if m else None
    if src == "manual":
        return q, "manual"
    if src == "unload_count":
        # No manifest and no scans: the bag count the driver typed when ending unloading.
        return q, "unload_count"
    if src == "unload" and closed:
        return ucnt, "unload"
    if src == "manifest" and m:
        return mcnt, "manifest"
    if closed:
        return ucnt, "unload"
    if m:
        return mcnt, "manifest"
    return q, "manual"

def _revised_qty(r):
    return _revised_qty_and_source(r)[0]

def _rev_row(rid):
    """What the Revised Qty rule needs for one request (quantity, source, manifest,
    unloading scan state and count)."""
    if LOCAL_MODE:
        row = next((x for x in _store["truck_requests"] if x["id"] == rid), None)
        if not row:
            return None
        out = dict(row)
        mf = next((m for m in _store["manifests"] if m.get("truck_request_id") == rid), None)
        out["manifest"] = {"id_count": len(mf.get("ids") or []) if mf.get("ids") is not None else int(mf.get("id_count") or 0)} if mf else None
        out["unload_scan_count"] = sum(1 for x in _store["scan_unload"] if x.get("request_id") == rid)
        return out
    row = db_1("SELECT id, quantity, revised_qty_src, unload_scan_closed_at FROM truck_requests WHERE id=%s", (rid,))
    if not row:
        return None
    mf = db_1("SELECT id_count FROM request_manifests WHERE truck_request_id=%s", (rid,))
    row["manifest"] = {"id_count": mf.get("id_count") or 0} if mf else None
    row["unload_scan_count"] = (db_1("SELECT COUNT(*) AS c FROM scan_unload_items WHERE request_id=%s", (rid,)) or {}).get("c") or 0
    return row

def _set_revised_src(rid, src):
    if LOCAL_MODE:
        for x in _store["truck_requests"]:
            if x["id"] == rid:
                x["revised_qty_src"] = src
        return
    db_x("UPDATE truck_requests SET revised_qty_src=%s WHERE id=%s", (src, rid))

def _id_list(v):
    """A dropdown filter: one id, or several separated by commas ('2,3'). [] = no filter."""
    if v is None:
        return []
    out = []
    for p in str(v).split(","):
        p = p.strip()
        if not p:
            continue
        try:
            out.append(int(p))
        except ValueError:
            raise HTTPException(400, f"Invalid filter value: {p}")
    return out

@app.get("/api/requests")
def list_requests(request: Request, status_id: Optional[str] = None, account_id: Optional[str] = None,
    department_id: Optional[str] = None, origin_port_id: Optional[str] = None,
    destination_port_id: Optional[str] = None, truck_type_id: Optional[str] = None,
    vendor_id: Optional[str] = None, search: Optional[str] = None,
    booking_from: Optional[str] = None, booking_to: Optional[str] = None,
    pickup_from: Optional[str] = None, pickup_to: Optional[str] = None,
    call_from: Optional[str] = None, call_to: Optional[str] = None,
    initial_call_from: Optional[str] = None, initial_call_to: Optional[str] = None,
    foul_from: Optional[str] = None, foul_to: Optional[str] = None,
    cancel_from: Optional[str] = None, cancel_to: Optional[str] = None,
    customs_from: Optional[str] = None, customs_to: Optional[str] = None,
    mawb: Optional[str] = None, plate: Optional[str] = None, trip: Optional[str] = None,
    manifest: Optional[str] = None,
    sort_by: str = "created_at", sort_dir: str = "desc", page: int = 1, per_page: int = 50):
    scope_vid, _ = vendor_scope(request)
    # Dropdown filters take one or more ids; text filters ignore stray spaces.
    status_id, account_id, department_id = _id_list(status_id), _id_list(account_id), _id_list(department_id)
    origin_port_id, destination_port_id = _id_list(origin_port_id), _id_list(destination_port_id)
    truck_type_id, vendor_id = _id_list(truck_type_id), _id_list(vendor_id)
    search, mawb, plate, trip = [(str(x).strip() or None) if x is not None else None for x in (search, mawb, plate, trip)]
    mans = {m.strip() for m in str(manifest or "").split(",") if m.strip() in ("missing", "uploaded")}
    manifest = next(iter(mans)) if len(mans) == 1 else None   # both ticked = every request
    if LOCAL_MODE:
        reqs = [row2d(r) for r in _store["truck_requests"]]
        trip_cache = {}
        _ucount = {}
        for s in _store["scan_unload"]:
            _ucount[s.get("request_id")] = _ucount.get(s.get("request_id"), 0) + 1
        for r in reqs:
            r["account_name"] = next((a["name"] for a in _store["accounts"] if a["id"] == r.get("account_id")), "")
            r["department_name"] = next((d["name"] for d in _store["departments"] if d["id"] == r.get("department_id")), "")
            r["origin_port_name"] = next((p["name"] for p in _store["ports"] if p["id"] == r.get("origin_port_id")), "")
            r["destination_port_name"] = next((p["name"] for p in _store["ports"] if p["id"] == r.get("destination_port_id")), "")
            r["status_name"] = next((s["name"] for s in _store["truck_statuses"] if s["id"] == r.get("status_id")), "")
            r["status_color"] = next((s["color"] for s in _store["truck_statuses"] if s["id"] == r.get("status_id")), "")
            r["truck_type_name"] = next((t["name"] for t in _store["truck_types"] if t["id"] == r.get("truck_type_id")), "")
            r["packaging_type_name"] = next((p["name"] for p in _store["packaging_types"] if p["id"] == r.get("packaging_type_id")), "")
            truck = next((t for t in _store["trucks"] if t["id"] == r.get("assigned_truck_id")), None)
            tv = truck.get("vendor_id") if truck else None
            if tv is None and r.get("vendor_id"): tv = r.get("vendor_id")
            r["vendor_name"] = next((v["name"] for v in _store["vendors"] if v["id"] == tv), "")
            r["plate_number"] = truck["plate_number"] if truck else ""
            r["updated_by"] = r.get("updated_by", "")
            updater = next((u for u in _store["users"] if u.get("email") == r.get("updated_by")), None)
            r["updated_by_name"] = updater.get("name", "") if updater else r.get("updated_by", "")
            r["updated_by_email"] = r.get("updated_by", "")
            r["foul_trip_approved_by"] = r.get("foul_trip_approved_by", "") or ""
            approver = next((u for u in _store["users"] if u.get("email") == r.get("foul_trip_approved_by")), None)
            r["foul_trip_approved_by_name"] = approver.get("name", "") if approver else r["foul_trip_approved_by"]
            r["foul_trip_approved_by_email"] = r["foul_trip_approved_by"]
            r["updated_at"] = to_gmt8(r.get("updated_at", ""))
            r["attachments"] = [row2d(a) for a in _store["attachments"] if a.get("truck_request_id") == r["id"]]
            _mf = next((m for m in _store["manifests"] if m.get("truck_request_id") == r["id"]), None)
            r["manifest"] = {"id": _mf.get("id"), "original_filename": _mf.get("original_filename"),
                             "file_size": _mf.get("file_size", 0), "id_count": len(_mf.get("ids") or []),
                             "created_at": _mf.get("created_at")} if _mf else None
            r["manifest_status"] = 1 if _mf else 0
            _da = _driver_row(r.get("driver_account_id")) if r.get("driver_account_id") else None
            r["driver_username"] = _da.get("username") if _da else None
            r["driver_name"] = _req_driver_name(r, (_da or {}).get("driver_name"))
            r["driver_phone"] = (_da or {}).get("driver_phone") or ""
            r["unload_scan_count"] = _ucount.get(r["id"], 0)
            r["unload_scan_closed"] = bool(r.get("unload_scan_closed_at"))
            r["pickup_scan_closed"] = bool(r.get("pickup_scan_closed_at"))
            r["revised_qty"] = _revised_qty(r)
            r["delivered_date"] = (r.get("end_unloading_datetime") or "")[:10]
            r.setdefault("unloading_remarks", None)
            r.setdefault("pickup_remarks", None)
            if r.get("assigned_truck_id") and r.get("status_id") in (2, 3, 4, 5, 7):
                truck_reqs = [x for x in _store["truck_requests"] if x.get("assigned_truck_id") == r["assigned_truck_id"]]
                r["trip_id"] = resolve_trip_id(r, truck_reqs)
                active = [x for x in truck_reqs if x.get("status_id") in (2, 3)]
                r["active_trip_count"] = len(active)
                r["is_consolidated"] = r.get("status_id") in (2, 3) and len(active) > 1
            else:
                r["trip_id"] = r.get("trip_id") or None
                cnt, consol = trip_counts_for(r, trip_cache)
                r["active_trip_count"] = cnt
                r["is_consolidated"] = consol
        if scope_vid is not None:
            reqs = [r for r in reqs if _owned_by_vendor(r, scope_vid)]
        if status_id: reqs = [r for r in reqs if r.get("status_id") in status_id]
        if account_id: reqs = [r for r in reqs if r.get("account_id") in account_id]
        if department_id: reqs = [r for r in reqs if r.get("department_id") in department_id]
        if origin_port_id: reqs = [r for r in reqs if r.get("origin_port_id") in origin_port_id]
        if destination_port_id: reqs = [r for r in reqs if r.get("destination_port_id") in destination_port_id]
        if truck_type_id: reqs = [r for r in reqs if r.get("truck_type_id") in truck_type_id]
        if vendor_id:
            def has_vid(r):
                truck = next((t for t in _store["trucks"] if t["id"] == r.get("assigned_truck_id")), None)
                # Same rule as the database: the truck's vendor, else the request's own.
                v = (truck or {}).get("vendor_id") or r.get("vendor_id")
                return v in vendor_id
            reqs = [r for r in reqs if has_vid(r)]
        if booking_from: reqs = [r for r in reqs if (r.get("booking_date") or "") >= booking_from]
        if booking_to: reqs = [r for r in reqs if (r.get("booking_date") or "") <= booking_to]
        if pickup_from: reqs = [r for r in reqs if (r.get("pickup_datetime") or "")[:10] >= pickup_from]
        if pickup_to: reqs = [r for r in reqs if (r.get("pickup_datetime") or "")[:10] <= pickup_to]
        if call_from: reqs = [r for r in reqs if str(r.get("final_call_datetime") or r.get("call_datetime") or "")[:10] >= call_from]
        if call_to: reqs = [r for r in reqs if str(r.get("final_call_datetime") or r.get("call_datetime") or "")[:10] <= call_to]
        if initial_call_from: reqs = [r for r in reqs if (r.get("call_datetime") or "")[:10] >= initial_call_from]
        if initial_call_to: reqs = [r for r in reqs if (r.get("call_datetime") or "")[:10] <= initial_call_to]
        if foul_from: reqs = [r for r in reqs if (r.get("foul_trip_date") or "")[:10] >= foul_from]
        if foul_to: reqs = [r for r in reqs if (r.get("foul_trip_date") or "")[:10] <= foul_to]
        if cancel_from: reqs = [r for r in reqs if (r.get("cancellation_date") or "")[:10] >= cancel_from]
        if cancel_to: reqs = [r for r in reqs if (r.get("cancellation_date") or "")[:10] <= cancel_to]
        if customs_from: reqs = [r for r in reqs if (r.get("customs_cleared_datetime") or "")[:10] >= customs_from]
        if customs_to: reqs = [r for r in reqs if (r.get("customs_cleared_datetime") or "")[:10] <= customs_to]
        if mawb:
            m = mawb.lower()
            reqs = [r for r in reqs if m in ((r.get("international_mawb") or "") + " " + (r.get("domestic_mawb") or "")).lower()]
        if plate:
            pl = plate.lower()
            reqs = [r for r in reqs if pl in (r.get("plate_number") or "").lower()]
        if trip:
            tp = trip.lower()
            reqs = [r for r in reqs if tp in (r.get("trip_id") or "").lower()]
        if manifest == "missing":
            reqs = [r for r in reqs if not r.get("manifest")]
        elif manifest == "uploaded":
            reqs = [r for r in reqs if r.get("manifest")]
        if search:
            s = search.lower()
            reqs = [r for r in reqs if s in " ".join(str(r.get(k) or "") for k in (
                "request_number", "requestor_name", "requestor_email", "vendor_name", "plate_number", "trip_id", "fid",
                "international_mawb", "domestic_mawb")).lower()]
        if sort_by == "trip_id":
            reqs.sort(key=lambda x: x.get("trip_id") or "", reverse=(sort_dir == "desc"))
        elif sort_by in ("quantity", "revised_qty"):
            reqs.sort(key=lambda x: x.get("revised_qty") or 0, reverse=(sort_dir == "desc"))
        else:
            reqs.sort(key=lambda x: ((v := x.get(sort_by, "")) is None, v if v is not None else 0), reverse=(sort_dir == "desc"))
        coords = get_port_coords_map()
        add_distances_to_requests(reqs, coords)
        total = len(reqs)
        start = (page - 1) * per_page
        page_items = [dict(x) for x in reqs[start:start + per_page]]
        _mark_trip_drivers(page_items)
        _mark_drop_reorder(page_items)
        _geo_out(page_items)
        return {"items": page_items, "total": total, "page": page, "per_page": per_page}

    wh, pa = ["1=1"], []
    if scope_vid is not None: wh.append("tr.vendor_id=%s"); pa.append(scope_vid)
    for col, ids in (("tr.status_id", status_id), ("tr.account_id", account_id), ("tr.department_id", department_id),
                     ("tr.origin_port_id", origin_port_id), ("tr.destination_port_id", destination_port_id),
                     ("tr.truck_type_id", truck_type_id), ("COALESCE(tk.vendor_id, tr.vendor_id)", vendor_id)):
        if ids:
            wh.append(f"{col} IN ({','.join(['%s'] * len(ids))})"); pa.extend(ids)
    if booking_from: wh.append("tr.booking_date>=%s"); pa.append(booking_from)
    if booking_to: wh.append("tr.booking_date<=%s"); pa.append(booking_to)
    if pickup_from: wh.append("DATE(tr.pickup_datetime)>=%s"); pa.append(pickup_from)
    if pickup_to: wh.append("DATE(tr.pickup_datetime)<=%s"); pa.append(pickup_to)
    if call_from: wh.append("DATE(COALESCE(tr.final_call_datetime, tr.call_datetime))>=%s"); pa.append(call_from)
    if call_to: wh.append("DATE(COALESCE(tr.final_call_datetime, tr.call_datetime))<=%s"); pa.append(call_to)
    if initial_call_from: wh.append("DATE(tr.call_datetime)>=%s"); pa.append(initial_call_from)
    if initial_call_to: wh.append("DATE(tr.call_datetime)<=%s"); pa.append(initial_call_to)
    if foul_from: wh.append("tr.foul_trip_date>=%s"); pa.append(foul_from)
    if foul_to: wh.append("tr.foul_trip_date<=%s"); pa.append(foul_to)
    if cancel_from: wh.append("tr.cancellation_date>=%s"); pa.append(cancel_from)
    if cancel_to: wh.append("tr.cancellation_date<=%s"); pa.append(cancel_to)
    if customs_from: wh.append("DATE(tr.customs_cleared_datetime)>=%s"); pa.append(customs_from)
    if customs_to: wh.append("DATE(tr.customs_cleared_datetime)<=%s"); pa.append(customs_to)
    if mawb: wh.append("(tr.international_mawb LIKE %s OR tr.domestic_mawb LIKE %s)"); pa.extend([f"%{mawb}%", f"%{mawb}%"])
    if plate: wh.append("tk.plate_number LIKE %s"); pa.append(f"%{plate}%")
    if trip: wh.append("tr.trip_id LIKE %s"); pa.append(f"%{trip}%")
    if search:
        # Same fields as the local search: request #, requestor, vendor, plate, trip ID, FID, MAWBs.
        wh.append("(tr.request_number LIKE %s OR tr.requestor_name LIKE %s OR tr.requestor_email LIKE %s OR v.name LIKE %s"
                  " OR vv.name LIKE %s OR tk.plate_number LIKE %s OR tr.trip_id LIKE %s OR tr.fid LIKE %s"
                  " OR tr.international_mawb LIKE %s OR tr.domestic_mawb LIKE %s)")
        s = f"%{search}%"; pa.extend([s] * 10)
    if manifest == "missing":
        wh.append("NOT EXISTS (SELECT 1 FROM request_manifests mf WHERE mf.truck_request_id=tr.id)")
    elif manifest == "uploaded":
        wh.append("EXISTS (SELECT 1 FROM request_manifests mf WHERE mf.truck_request_id=tr.id)")
    ws = " AND ".join(wh)
    if sort_by not in ("created_at", "request_number", "pickup_datetime", "status_id", "account_name", "department_name", "origin_port_name", "destination_port_name", "truck_type_name", "packaging_type_name", "quantity", "initial_quantity", "vendor_name", "plate_number", "booking_date", "trip_id", "status_name", "call_datetime", "customs_cleared_datetime", "special_instructions", "arrived_pickup_datetime", "start_loading_datetime", "end_loading_datetime", "arrived_dest_datetime", "start_unloading_datetime", "end_unloading_datetime", "unloading_remarks", "pickup_remarks",               "foul_trip_reason", "international_mawb", "domestic_mawb", "fid", "delivered_date", "foul_trip_date", "cancellation_date", "manifest_status", "updated_at",               "revised_qty", "unload_scan_count", "driver_username", "driver_name", "driver_phone"):
        sort_by = "created_at"
    _MFSQL = "EXISTS (SELECT 1 FROM request_manifests mf WHERE mf.truck_request_id=tr.id)"
    _MFCNT = "(SELECT COALESCE(MAX(mf.id_count),0) FROM request_manifests mf WHERE mf.truck_request_id=tr.id)"
    _UCNT = "(SELECT COUNT(*) FROM scan_unload_items si WHERE si.request_id=tr.id)"
    _REVQTY = (f"(CASE WHEN tr.revised_qty_src IN ('manual','unload_count') THEN COALESCE(tr.quantity,0) "
               f"WHEN tr.revised_qty_src='unload' AND tr.unload_scan_closed_at IS NOT NULL THEN {_UCNT} "
               f"WHEN tr.revised_qty_src='manifest' AND {_MFSQL} THEN {_MFCNT} "
               f"WHEN tr.unload_scan_closed_at IS NOT NULL THEN {_UCNT} WHEN {_MFSQL} THEN {_MFCNT} "
               f"ELSE COALESCE(tr.quantity,0) END)")
    sort_map = {"account_name": "a.name", "department_name": "d.name", "origin_port_name": "po.name", "destination_port_name": "pd.name", "truck_type_name": "tt.name", "packaging_type_name": "pt.name", "quantity": _REVQTY, "revised_qty": _REVQTY, "unload_scan_count": _UCNT, "driver_username": "da.username", "driver_name": "COALESCE(NULLIF(da.driver_name,''), tr.pickup_driver_name, tr.pickup_driver_email)", "driver_phone": "da.driver_phone", "vendor_name": "COALESCE(v.name, vv.name)", "plate_number": "tk.plate_number", "booking_date": "tr.booking_date", "status_name": "ts.name", "delivered_date": "tr.end_unloading_datetime"}
    if sort_by == "trip_id":
        order_col = "tr.created_at"
    elif sort_by == "manifest_status":
        order_col = "(CASE WHEN EXISTS (SELECT 1 FROM request_manifests ms WHERE ms.truck_request_id=tr.id) THEN 1 ELSE 0 END)"
    else:
        order_col = sort_map.get(sort_by, f"tr.{sort_by}")
    sd = "DESC" if sort_dir == "desc" else "ASC"
    joins = """FROM truck_requests tr
        LEFT JOIN accounts a ON tr.account_id=a.id
        LEFT JOIN departments d ON tr.department_id=d.id LEFT JOIN ports po ON tr.origin_port_id=po.id
        LEFT JOIN ports pd ON tr.destination_port_id=pd.id LEFT JOIN truck_statuses ts ON tr.status_id=ts.id
        LEFT JOIN truck_types tt ON tr.truck_type_id=tt.id LEFT JOIN packaging_types pt ON tr.packaging_type_id=pt.id
        LEFT JOIN trucks tk ON tr.assigned_truck_id=tk.id LEFT JOIN vendors v ON tk.vendor_id=v.id
        LEFT JOIN vendors vv ON tr.vendor_id=vv.id LEFT JOIN users uu ON tr.updated_by=uu.email
        LEFT JOIN users fa ON tr.foul_trip_approved_by=fa.email
        LEFT JOIN driver_accounts da ON tr.driver_account_id=da.id"""
    total = (db_1(f"SELECT COUNT(*) as c {joins} WHERE {ws}", tuple(pa)) or {}).get("c", 0)
    pa.extend([per_page, (page - 1) * per_page])
    items = db_q(f"""SELECT tr.*, a.name as account_name, d.name as department_name,
        po.name as origin_port_name, pd.name as destination_port_name,
        ts.name as status_name, ts.color as status_color,
        tt.name as truck_type_name, pt.name as packaging_type_name,
        tk.plate_number, COALESCE(v.name, vv.name) as vendor_name, tr.updated_by, tr.updated_at,
        uu.name as updated_by_name, tr.updated_by as updated_by_email,
        da.username as driver_username, COALESCE(da.driver_name,'') as driver_name,
        COALESCE(da.driver_phone,'') as driver_phone,
        COALESCE(fa.name, tr.foul_trip_approved_by) as foul_trip_approved_by_name,
        tr.foul_trip_approved_by as foul_trip_approved_by_email
        {joins}
        WHERE {ws} ORDER BY {order_col} {sd} LIMIT %s OFFSET %s""", tuple(pa))
    for i in items: i["attachments"] = db_q("SELECT * FROM truck_request_attachments WHERE truck_request_id=%s", (i["id"],))
    for i in items: i["driver_name"] = _req_driver_name(i, i.get("driver_name"))
    _mids = [i["id"] for i in items]
    _mans = db_q("SELECT * FROM request_manifests WHERE truck_request_id IN (%s)" % ",".join(["%s"] * len(_mids)), tuple(_mids)) if _mids else []
    _mmap = {m["truck_request_id"]: m for m in _mans}
    _ucnt = {}
    if _mids:
        for s in db_q("SELECT request_id, COUNT(*) as c FROM scan_unload_items WHERE request_id IN (%s) GROUP BY request_id" % ",".join(["%s"] * len(_mids)), tuple(_mids)):
            _ucnt[s["request_id"]] = s.get("c") or 0
    for i in items:
        m = _mmap.get(i["id"])
        i["manifest"] = {"id": m["id"], "original_filename": m["original_filename"], "file_size": m["file_size"],
                         "id_count": m.get("id_count") or 0, "created_at": m.get("created_at")} if m else None
        i["manifest_status"] = 1 if m else 0
        i["unload_scan_count"] = _ucnt.get(i["id"], 0)
        i["unload_scan_closed"] = bool(i.get("unload_scan_closed_at"))
        i["pickup_scan_closed"] = bool(i.get("pickup_scan_closed_at"))
        i["revised_qty"] = _revised_qty(i)
        i["updated_at"] = to_gmt8(i.get("updated_at"))
    trip_cache = {}
    for i in items:
        if i.get("assigned_truck_id") and i.get("status_id") in (2, 3, 4, 5, 7):
            truck_reqs = db_q("""SELECT id, request_number, status_id, drop_sequence, trip_id,
                account_id, assigned_truck_id FROM truck_requests WHERE assigned_truck_id=%s""",
                (i["assigned_truck_id"],))
            i["trip_id"] = resolve_trip_id(i, truck_reqs)
            active = [x for x in truck_reqs if x.get("status_id") in (2, 3)]
            i["active_trip_count"] = len(active)
            i["is_consolidated"] = i.get("status_id") in (2, 3) and len(active) > 1
        else:
            i["trip_id"] = i.get("trip_id") or None
            cnt, consol = trip_counts_for(i, trip_cache)
            i["active_trip_count"] = cnt
            i["is_consolidated"] = consol
        i["delivered_date"] = (i.get("end_unloading_datetime") or "")[:10]
    if sort_by == "trip_id":
        items.sort(key=lambda x: x.get("trip_id") or "", reverse=(sort_dir == "desc"))
    coords = get_port_coords_map()
    add_distances_to_requests(items, coords)
    _mark_trip_drivers(items)
    _mark_drop_reorder(items)
    _geo_out(items)
    return {"items": items, "total": total, "page": page, "per_page": per_page}

def _mark_drop_reorder(items):
    """drop_reorder_ok: the Masterlist shows the drop # arrows. Allocated trips, and In Transit
    trips (driver departed) until the driver arrives at the first drop."""
    started = {}
    for i in items:
        b = trip_base(i.get("trip_id")) if i.get("trip_id") else None
        if not b or i.get("status_id") not in (2, 3):
            i["drop_reorder_ok"] = False
            continue
        if i.get("status_id") == 2:
            i["drop_reorder_ok"] = True
            continue
        if b not in started:
            started[b] = trip_drop_started(b)
        i["drop_reorder_ok"] = not started[b]

def _mark_trip_drivers(items):
    """trip_has_driver: an Allocated request whose trip has a driver on any of its
    requests - each of them gets the "remove driver" button, not only the ones that
    carry the driver themselves."""
    bases = {trip_base(i.get("trip_id")) for i in items if i.get("status_id") == 2 and i.get("trip_id")}
    bases.discard(None)
    with_driver = set()
    if bases:
        if LOCAL_MODE:
            rows = [x for x in _store["truck_requests"]
                    if x.get("status_id") == 2 and x.get("driver_account_id") and x.get("trip_id")]
        else:
            rows = db_q("""SELECT trip_id FROM truck_requests
                WHERE status_id=2 AND driver_account_id IS NOT NULL AND trip_id IS NOT NULL""")
        with_driver = {trip_base(x.get("trip_id")) for x in rows} & bases
    for i in items:
        i["trip_has_driver"] = bool(i.get("status_id") == 2 and (
            i.get("driver_account_id") or (i.get("trip_id") and trip_base(i.get("trip_id")) in with_driver)))

# ---------------------------------------------------------------------------
# CSV bulk creation (New Request page)
# ---------------------------------------------------------------------------

BULK_HEADER_MAP = {
    "department": "department", "dept": "department",
    "originport": "origin_port", "origin": "origin_port",
    "account": "account", "accountname": "account",
    "destinationport": "destination_port", "destination": "destination_port", "destport": "destination_port", "dest": "destination_port",
    "packagingtype": "packaging", "packaging": "packaging", "pkg": "packaging",
    "quantity": "quantity", "qty": "quantity",
    "internationalmawb": "international_mawb", "imawb": "international_mawb",
    "domesticmawb": "domestic_mawb", "dmawb": "domestic_mawb",
    "fid": "fid",
    "initialcalldatetimetbc": "call_datetime", "initialcalldatetime": "call_datetime", "calltbc": "call_datetime",
    "customscleareddatetime": "customs_cleared_datetime", "customs": "customs_cleared_datetime", "customscleared": "customs_cleared_datetime",
    "weightkg": "weight_kg", "weight": "weight_kg",
    "volumecbm": "volume_cbm", "volume": "volume_cbm",
    "specialinstructions": "special_instructions", "notes": "special_instructions", "remarks": "special_instructions",
}
BULK_REQUIRED = ("department", "origin_port", "account", "destination_port", "packaging", "quantity", "call_datetime")
BULK_LABELS = {
    "department": "Department", "origin_port": "Origin Port", "account": "Account",
    "destination_port": "Destination Port", "packaging": "Packaging Type", "quantity": "Quantity",
    "international_mawb": "International MAWB", "domestic_mawb": "Domestic MAWB", "fid": "FID",
    "call_datetime": "Initial Call datetime (TBC)", "customs_cleared_datetime": "Customs Cleared Date/Time",
    "weight_kg": "Weight (KG)", "volume_cbm": "Volume (CBM)", "special_instructions": "Special Instructions",
}
BULK_COLUMNS = tuple(BULK_LABELS.keys())

def _norm_hdr(h):
    return re.sub(r"[^a-z0-9]", "", str(h or "").lower())

def _bulk_txt(v):
    return re.sub(r"\s+", " ", str(v or "")).strip()

def _bulk_ctx():
    def lc_map(rows):
        out = {}
        for x in rows:
            k = str(x.get("name") or "").strip().lower()
            if k and k not in out:
                out[k] = x.get("id")
        return out
    if LOCAL_MODE:
        accs = _store["accounts"]
        return {"departments": lc_map(_store["departments"]), "ports": lc_map(_store["ports"]),
                "accounts": lc_map([a for a in accs if _as_active(a.get("is_active"))]),
                "accounts_inactive": lc_map([a for a in accs if not _as_active(a.get("is_active"))]),
                "packaging": lc_map(_store["packaging_types"])}
    accs = db_q("SELECT id, name, is_active FROM accounts")
    return {"departments": lc_map(db_q("SELECT id, name FROM departments")),
            "ports": lc_map(db_q("SELECT id, name FROM ports")),
            "accounts": lc_map([a for a in accs if _as_active(a.get("is_active"))]),
            "accounts_inactive": lc_map([a for a in accs if not _as_active(a.get("is_active"))]),
            "packaging": lc_map(db_q("SELECT id, name FROM packaging_types"))}

_BULK_MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}
BULK_DT_HELP = ("not a valid date/time - use e.g. 2026-10-15 09:00, 15/10/2026 9:00 "
                "or 15-Oct-2026 9:00")

def _bulk_parse_dt(v):
    """Read a date/time the way people (and Excel) write it.

    Excel re-saves the template's '2026-10-15 09:00' in the computer's own format,
    e.g. '15/10/2026 9:00' or '10/15/2026 9:00 AM', so all of these are accepted:
    YYYY-MM-DD / YYYY/MM/DD, DD/MM/YYYY (MM/DD/YYYY only when the second number
    can only be a day, e.g. 10/15/2026), DD-Mon-YYYY, 2-digit years,
    optional HH:MM[:SS] with AM/PM, and Excel serial numbers.
    Day-first is used when both readings are possible (Philippine format)."""
    s = _bulk_txt(v).replace("T", " ").replace(".", "/") if not re.fullmatch(r"\d+(\.\d+)?", _bulk_txt(v)) else _bulk_txt(v)
    if not s:
        return None, None
    # Excel serial date (days since 1899-12-30), with an optional time fraction.
    if re.fullmatch(r"\d+(\.\d+)?", s):
        try:
            f = float(s)
            if 20000 < f < 80000:
                d = datetime(1899, 12, 30) + timedelta(days=f)
                d = d.replace(second=0, microsecond=0) + timedelta(minutes=1 if d.second >= 30 else 0)
                return (d.strftime("%Y-%m-%dT%H:%M") if f % 1 else d.strftime("%Y-%m-%d")), None
        except (ValueError, OverflowError):
            pass
        return None, BULK_DT_HELP
    m = re.match(r"^(\S+)(?:\s+(\d{1,2}):(\d{2})(?::(\d{2}))?\s*([AaPp][Mm])?)?$", s)
    if not m:
        return None, BULK_DT_HELP
    dpart, hh, mi, ss, ampm = m.groups()
    y = mo = dd = None
    parts = re.split(r"[-/]", dpart)
    if len(parts) != 3:
        return None, BULK_DT_HELP
    a, b, c = parts
    try:
        if re.fullmatch(r"\d{4}", a):                       # YYYY-MM-DD
            y, mo, dd = int(a), int(b), int(c)
        elif b.isalpha():                                    # 15-Oct-2026
            mo = _BULK_MONTHS.get(b[:3].lower())
            dd, y = int(a), int(c)
        else:                                                # DD/MM/YYYY or MM/DD/YYYY
            p1, p2, y = int(a), int(b), int(c)
            if p1 > 12 or p2 <= 12:
                dd, mo = p1, p2                              # day first (default)
            else:
                mo, dd = p1, p2                              # 10/15/2026 can only be month first
        if y is not None and y < 100:
            y += 2000
    except ValueError:
        return None, BULK_DT_HELP
    if not (y and mo and dd):
        return None, BULK_DT_HELP
    h = int(hh) if hh is not None else 0
    if ampm:
        if h < 1 or h > 12:
            return None, BULK_DT_HELP
        h = (h % 12) + (12 if ampm.lower() == "pm" else 0)
    try:
        d = datetime(y, mo, dd, h, int(mi or 0), int(ss or 0))
    except ValueError:
        return None, "not a real calendar date"
    if hh is not None:
        return d.strftime("%Y-%m-%dT%H:%M"), None
    return d.strftime("%Y-%m-%d"), None

def _bulk_validate_row(data, ctx):
    """Validate one CSV row against master data -> (issues, resolved ids/values)."""
    issues = []

    def txt(k):
        return _bulk_txt(data.get(k))

    # name -> id lookups
    dep = None
    if not txt("department"):
        issues.append("Department is required")
    else:
        dep = ctx["departments"].get(txt("department").lower())
        if dep is None:
            issues.append(f'Department "{txt("department")}" not found in Master Library')
    acc = None
    if not txt("account"):
        issues.append("Account is required")
    else:
        acc = ctx["accounts"].get(txt("account").lower())
        if acc is None:
            if txt("account").lower() in (ctx.get("accounts_inactive") or {}):
                issues.append(f'Account "{txt("account")}" is inactive - pick an active account')
            else:
                issues.append(f'Account "{txt("account")}" not found in Master Library')
    org = None
    if not txt("origin_port"):
        issues.append("Origin Port is required")
    else:
        org = ctx["ports"].get(txt("origin_port").lower())
        if org is None:
            issues.append(f'Origin Port "{txt("origin_port")}" not found in Master Library')
    dst = None
    if not txt("destination_port"):
        issues.append("Destination Port is required")
    else:
        dst = ctx["ports"].get(txt("destination_port").lower())
        if dst is None:
            issues.append(f'Destination Port "{txt("destination_port")}" not found in Master Library')
    if org is not None and dst is not None and org == dst:
        issues.append("Destination Port cannot be the same as Origin Port")
    pkg = None
    if not txt("packaging"):
        issues.append("Packaging Type is required")
    else:
        pkg = ctx["packaging"].get(txt("packaging").lower())
        if pkg is None:
            issues.append(f'Packaging Type "{txt("packaging")}" not found in Master Library')
    qty = None
    q = txt("quantity")
    if not q:
        issues.append("Quantity is required")
    else:
        try:
            fq = float(q)
            if fq != int(fq) or int(fq) < 1:
                raise ValueError
            qty = int(fq)
        except Exception:
            issues.append(f'Quantity "{q}" must be a whole number of at least 1')
    wt = 0.0
    if txt("weight_kg"):
        try:
            wt = float(txt("weight_kg"))
            if wt < 0:
                raise ValueError
        except Exception:
            issues.append(f'Weight (KG) "{txt("weight_kg")}" must be a number')
    vol = 0.0
    if txt("volume_cbm"):
        try:
            vol = float(txt("volume_cbm"))
            if vol < 0:
                raise ValueError
        except Exception:
            issues.append(f'Volume (CBM) "{txt("volume_cbm")}" must be a number')
    call_dt, call_err = _bulk_parse_dt(data.get("call_datetime"))
    if call_err:
        issues.append(f'Initial Call datetime (TBC) {call_err}')
    elif not call_dt:
        issues.append("Initial Call datetime (TBC) is required")
    cust_dt, cust_err = _bulk_parse_dt(data.get("customs_cleared_datetime"))
    if cust_err:
        issues.append(f'Customs Cleared Date/Time {cust_err}')
    imawb = txt("international_mawb")
    dmawb = txt("domestic_mawb")
    if len(imawb) > 100:
        issues.append("International MAWB is too long (max 100 characters)")
    if len(dmawb) > 100:
        issues.append("Domestic MAWB is too long (max 100 characters)")
    fid = txt("fid")
    if len(fid) > FID_MAX:
        issues.append(f"FID is too long (max {FID_MAX} characters)")
    if _bulk_is_example(data):
        issues.append("This is the template's example row - it is never created")
    resolved = {
        "account_id": acc, "department_id": dep, "origin_port_id": org, "destination_port_id": dst,
        "packaging_type_id": pkg, "quantity": qty, "international_mawb": imawb or None,
        "domestic_mawb": dmawb or None, "fid": fid or None, "call_datetime": call_dt, "customs_cleared_datetime": cust_dt,
        "weight_kg": wt, "volume_cbm": vol, "special_instructions": txt("special_instructions"),
    }
    return issues, resolved

def _bulk_parse_csv(content: bytes):
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = content.decode("latin-1", errors="replace")
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
    except Exception:
        dialect = csv.excel
    rows = list(csv.reader(io.StringIO(text), dialect))
    if not rows:
        raise HTTPException(400, "The CSV file is empty")
    colmap = {}
    for i, h in enumerate(rows[0]):
        key = BULK_HEADER_MAP.get(_norm_hdr(h))
        if key and key not in colmap:
            colmap[key] = i
    missing = [BULK_LABELS[k] for k in BULK_REQUIRED if k not in colmap]
    if missing:
        raise HTTPException(400, "Missing required column(s): " + ", ".join(missing))
    out = []
    for ln, r in enumerate(rows[1:], start=2):
        if not any(str(c).strip() for c in r):
            continue
        data = {key: (r[i] if i < len(r) else "") for key, i in colmap.items()}
        out.append((ln, data))
    return out

def _bulk_lists():
    """Master Library names offered in the bulk template (the same tables the upload
    is checked against), de-duplicated and sorted A-Z so the drop-down is easy to scan
    (Excel for Microsoft 365 also narrows the list as you type)."""
    def names(rows):
        out, seen = [], set()
        for x in rows:
            n = str(x.get("name") or "").strip()
            if n and n.lower() not in seen:
                seen.add(n.lower())
                out.append(n)
        return sorted(out, key=lambda v: v.lower())
    if LOCAL_MODE:
        return {"departments": names(_store["departments"]),
                "accounts": names([a for a in _store["accounts"] if _as_active(a.get("is_active"))]),
                "packaging": names(_store["packaging_types"]), "ports": names(_store["ports"])}
    return {"departments": names(db_q("SELECT name FROM departments ORDER BY id")),
            "accounts": names(db_q("SELECT name FROM accounts WHERE is_active=1 ORDER BY id")),
            "packaging": names(db_q("SELECT name FROM packaging_types ORDER BY id")),
            "ports": names(db_q("SELECT name FROM ports ORDER BY id"))}

BULK_XLSX_ROWS = 2000      # rows of the template that get the drop-down lists
BULK_EXAMPLE_NOTE = "EXAMPLE ROW - delete this row before uploading"
# Example-row notes of this and earlier templates: such a row is skipped, never created.
BULK_EXAMPLE_NOTES = {BULK_EXAMPLE_NOTE.lower(), "example row - replace or delete it"}

def _bulk_is_example(data):
    return _bulk_txt((data or {}).get("special_instructions")).lower() in BULK_EXAMPLE_NOTES

def _bulk_template_xlsx(lists) -> bytes:
    """The bulk template as an Excel workbook: a Requests sheet with one example row and
    drop-down lists (from the Master Library) for Department, Origin Port, Account,
    Destination Port and Packaging Type; a Lists sheet holding those names; and a
    short How to fill in sheet."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.worksheet.datavalidation import DataValidation
    from openpyxl.workbook.defined_name import DefinedName
    from openpyxl.utils import get_column_letter
    wb = Workbook()
    ws = wb.active
    ws.title = "Requests"
    cols = list(BULK_COLUMNS)
    head_fill = PatternFill("solid", fgColor="1E40AF")
    req_fill = PatternFill("solid", fgColor="B91C1C")
    for c, key in enumerate(cols, start=1):
        cell = ws.cell(row=1, column=c, value=BULK_LABELS[key])
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = req_fill if key in BULK_REQUIRED else head_fill
        cell.alignment = Alignment(vertical="center", wrap_text=True)
        ws.column_dimensions[get_column_letter(c)].width = {"special_instructions": 32, "call_datetime": 22,
            "customs_cleared_datetime": 22, "account": 22, "origin_port": 20, "destination_port": 20}.get(key, 16)
    ws.row_dimensions[1].height = 32
    ws.freeze_panes = "A2"
    # Lists sheet + named ranges for the drop-downs
    ls = wb.create_sheet("Lists")
    list_cols = [("department", "departments", "Departments"), ("origin_port", "ports", "Ports"),
                 ("account", "accounts", "Accounts"), ("packaging", "packaging", "PackagingTypes")]
    named = {}
    for i, (_k, lk, nm) in enumerate(list_cols, start=1):
        vals = lists.get(lk) or []
        ls.cell(row=1, column=i, value={"Departments": "Department", "Ports": "Origin / Destination Port",
                                        "Accounts": "Account", "PackagingTypes": "Packaging Type"}[nm]).font = Font(bold=True)
        for r, v in enumerate(vals, start=2):
            ls.cell(row=r, column=i, value=v)
        ls.column_dimensions[get_column_letter(i)].width = 28
        if vals:
            col = get_column_letter(i)
            ref = f"Lists!${col}$2:${col}${len(vals) + 1}"
            wb.defined_names[nm] = DefinedName(nm, attr_text=ref)
            named[lk] = nm
    ls.sheet_state = "hidden"
    last = BULK_XLSX_ROWS + 1
    col_of = {k: get_column_letter(i) for i, k in enumerate(cols, start=1)}
    for key, lk in (("department", "departments"), ("origin_port", "ports"), ("account", "accounts"),
                    ("destination_port", "ports"), ("packaging", "packaging")):
        if lk not in named:
            continue
        dv = DataValidation(type="list", formula1="=" + named[lk], allow_blank=True, showDropDown=False)
        dv.error = f"Pick a {BULK_LABELS[key]} from the list (Master Library)."
        dv.errorTitle = BULK_LABELS[key]
        dv.prompt = f"Choose from the list"
        dv.promptTitle = BULK_LABELS[key]
        dv.showErrorMessage = True
        dv.showInputMessage = True
        ws.add_data_validation(dv)
        dv.add(f"{col_of[key]}2:{col_of[key]}{last}")
    q = DataValidation(type="whole", operator="greaterThanOrEqual", formula1="1", allow_blank=True)
    q.error, q.errorTitle, q.showErrorMessage = "Quantity must be a whole number of at least 1.", "Quantity", True
    ws.add_data_validation(q)
    q.add(f"{col_of['quantity']}2:{col_of['quantity']}{last}")
    for key in ("weight_kg", "volume_cbm"):
        d = DataValidation(type="decimal", operator="greaterThanOrEqual", formula1="0", allow_blank=True)
        d.error, d.errorTitle, d.showErrorMessage = f"{BULK_LABELS[key]} must be a number (0 or more).", BULK_LABELS[key], True
        ws.add_data_validation(d)
        d.add(f"{col_of[key]}2:{col_of[key]}{last}")
    for key in ("call_datetime", "customs_cleared_datetime"):
        for r in range(2, last + 1):
            ws[f"{col_of[key]}{r}"].number_format = "yyyy-mm-dd hh:mm"
    for key in ("international_mawb", "domestic_mawb", "fid"):
        for r in range(2, last + 1):
            ws[f"{col_of[key]}{r}"].number_format = "@"
    # one example row, from the real Master Library
    depts, pts, accts, pkgs = lists["departments"], lists["ports"], lists["accounts"], lists["packaging"]
    now = datetime.now().replace(second=0, microsecond=0)
    ex = {"department": depts[0] if depts else "", "origin_port": pts[0] if pts else "",
          "account": accts[0] if accts else "", "destination_port": pts[1] if len(pts) > 1 else (pts[0] if pts else ""),
          "packaging": pkgs[0] if pkgs else "", "quantity": 10, "international_mawb": "988-12345678",
          "domestic_mawb": "DOM-00123", "fid": "FID-0001", "call_datetime": now.replace(hour=9, minute=0) + timedelta(days=1),
          "customs_cleared_datetime": now.replace(hour=10, minute=0) + timedelta(days=1),
          "weight_kg": 150.5, "volume_cbm": 1.25, "special_instructions": BULK_EXAMPLE_NOTE}
    from openpyxl.comments import Comment
    ex_fill = PatternFill("solid", fgColor="FEF3C7")
    for c, key in enumerate(cols, start=1):
        cell = ws.cell(row=2, column=c, value=ex[key])
        cell.font = Font(italic=True, color="92400E", bold=(key == "special_instructions"))
        cell.fill = ex_fill
    note = Comment("EXAMPLE ROW (yellow): delete this whole row before you upload, then add your "
                   "own requests from row 2. If you keep it, it is skipped - it is never created.",
                   "XB Special Projects Truck Booking", width=320, height=110)
    ws.cell(row=2, column=1).comment = note
    hs = wb.create_sheet("How to fill in")
    tips = [
        "How to fill in the bulk request template",
        "",
        "1. Row 2 (yellow) is only an EXAMPLE: delete that row first (right-click the row number 2 > Delete), then fill one request per row from row 2.",
        "   A row whose Special Instructions still says 'EXAMPLE ROW - delete this row before uploading' is skipped and never created.",
        "2. Red headers are required: Department, Origin Port, Account, Destination Port, Packaging Type, Quantity, Initial Call datetime (TBC).",
        "3. Department, Origin Port, Account, Destination Port and Packaging Type have drop-down lists from the Master Library (A-Z) - click the cell and pick from the list,"
        " or start typing: Excel for Microsoft 365 (and Excel on the web / Google Sheets) then shows only the names that match (e.g. CARGO -> CARGOHAUS CRK, CARGOHAUS MNL).",
        "   FID is optional. A manifest file can be added per row on the New Request page after you upload this file.",
        "4. Dates and times: type e.g. 2026-10-15 09:00 (or 15/10/2026 9:00).",
        "5. Save the file as Excel (.xlsx) and upload it on the New Request page. Every row is checked before anything is created.",
        "",
        f"The drop-down lists were taken from the Master Library on {now.strftime('%Y-%m-%d %H:%M')}. "
        "If something was added since, download the template again.",
    ]
    for r, t in enumerate(tips, start=1):
        hs.cell(row=r, column=1, value=t).font = Font(bold=(r in (1, 3)), size=13 if r == 1 else 11,
                                                      color="B91C1C" if r in (3, 4) else None)
    hs.column_dimensions["A"].width = 140
    wb.active = 0
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()

def _bulk_cell_txt(v):
    """An Excel cell as the text the row checks expect."""
    if v is None:
        return ""
    if isinstance(v, datetime):
        return v.strftime("%Y-%m-%d %H:%M") if (v.hour or v.minute) else v.strftime("%Y-%m-%d")
    if hasattr(v, "strftime"):   # a date
        return v.strftime("%Y-%m-%d")
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)

def _bulk_parse_xlsx(content: bytes):
    """Rows of an Excel bulk file: the Requests sheet (or the first sheet with the headers)."""
    try:
        from openpyxl import load_workbook
    except ImportError:
        raise HTTPException(500, "Excel support (openpyxl) is not installed on this server")
    try:
        wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    except Exception:
        raise HTTPException(400, "Cannot read this file - please upload the Excel template (.xlsx) or a CSV file")
    try:
        sheets = list(wb.worksheets)
        for ws in sheets:
            _xl_full_sheet(ws)
        order = [w for w in sheets if str(w.title).strip().lower() == "requests"] + \
                [w for w in sheets if str(w.title).strip().lower() not in ("requests", "lists", "how to fill in")]
        for ws in order:
            rows = []
            for r in ws.iter_rows(values_only=True):
                rows.append([_bulk_cell_txt(v) for v in (r or ())])
                if len(rows) > 20000:
                    raise HTTPException(400, "Too many rows in the file (max 20,000)")
            if not rows:
                continue
            colmap = {}
            for i, h in enumerate(rows[0]):
                key = BULK_HEADER_MAP.get(_norm_hdr(h))
                if key and key not in colmap:
                    colmap[key] = i
            if not colmap:
                continue
            missing = [BULK_LABELS[k] for k in BULK_REQUIRED if k not in colmap]
            if missing:
                raise HTTPException(400, "Missing required column(s): " + ", ".join(missing))
            out = []
            for ln, r in enumerate(rows[1:], start=2):
                if not any(str(c).strip() for c in r):
                    continue
                out.append((ln, {key: (r[i] if i < len(r) else "") for key, i in colmap.items()}))
            return out
    finally:
        try:
            wb.close()
        except Exception:
            pass
    raise HTTPException(400, "Could not find the request columns - please use the Excel template from this page")

@app.get("/api/requests/bulk-template")
def bulk_template(request: Request, format: str = "xlsx"):
    get_user(request)
    lists = _bulk_lists()
    if format != "csv":
        data = _bulk_template_xlsx(lists)
        return Response(data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": 'attachment; filename="bulk_requests_template.xlsx"'})
    depts, accts, pkgs, pts = lists["departments"], lists["accounts"], lists["packaging"], lists["ports"]
    ex_dept = depts[0] if depts else "PHCC"
    ex_acct = accts[0] if accts else "Ninja Van PH"
    ex_pkg = pkgs[0] if pkgs else "Pallet"
    ex_org = pts[0] if pts else "Manila Port"
    ex_dst = pts[1] if len(pts) > 1 else ("Cebu Port" if ex_org != "Cebu Port" else "Davao Port")
    ex = [ex_dept, ex_org, ex_acct, ex_dst, ex_pkg, "10", "988-12345678", "DOM-00123", "FID-0001",
          "2026-10-15 09:00", "2026-10-15 10:00", "150.5", "1.25", "Handle with care"]
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow([BULK_LABELS[k] for k in BULK_COLUMNS])
    w.writerow(ex)
    return Response("\ufeff" + buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="bulk_requests_template.csv"'})

@app.post("/api/requests/bulk/validate")
async def bulk_validate(request: Request, file: UploadFile = File(...)):
    get_user(request)
    content = await file.read()
    if len(content) > 10 * 1024 * 1024:
        raise HTTPException(400, "The file is too large (max 10MB)")
    if not content:
        raise HTTPException(400, "The uploaded file is empty")
    ext = os.path.splitext(file.filename or "")[1].lower()
    is_xlsx = ext in (".xlsx", ".xlsm") or content[:2] == b"PK"
    if not is_xlsx and ext not in ("", ".csv", ".txt"):
        raise HTTPException(400, "Upload the Excel template (.xlsx) or a CSV file")
    ctx = await run_in_threadpool(_bulk_ctx)
    parsed = await run_in_threadpool(_bulk_parse_xlsx if is_xlsx else _bulk_parse_csv, content)
    out = []
    for ln, data in parsed:
        if _bulk_is_example(data):
            # The template's example row: skipped (not an error), never created.
            out.append({"row": ln, "data": data, "issues": [], "valid": False, "skipped": True,
                        "note": "Template example row - skipped. Delete it from the file; if this row is a real "
                                "request, clear its Special Instructions note and upload again."})
            continue
        issues, _resolved = _bulk_validate_row(data, ctx)
        out.append({"row": ln, "data": data, "issues": issues, "valid": not issues})
    ready = sum(1 for r in out if r["valid"])
    skipped = sum(1 for r in out if r.get("skipped"))
    return {"total": len(out), "ready_count": ready, "skipped_count": skipped,
            "issue_count": len(out) - ready - skipped, "rows": out}

@app.post("/api/requests/bulk")
async def bulk_create(request: Request):
    user = get_user(request)
    body = await request.json()
    rows = body.get("rows")
    if not isinstance(rows, list) or not rows:
        raise HTTPException(400, "No rows to create - upload the template first")
    ctx = await run_in_threadpool(_bulk_ctx)
    results, created, failed = [], 0, 0
    for i, data in enumerate(rows, start=1):
        row_no = data.get("_row") if isinstance(data, dict) and isinstance(data.get("_row"), int) else i
        if not isinstance(data, dict):
            failed += 1
            results.append({"row": row_no, "ok": False, "issues": ["Invalid row"]})
            continue
        issues, resolved = _bulk_validate_row(data, ctx)
        if issues:
            failed += 1
            results.append({"row": row_no, "ok": False, "issues": issues})
            continue
        try:
            inserted = _insert_request(user, resolved)
            created += 1
            results.append({"row": row_no, "ok": True, "request_number": (inserted or {}).get("request_number", ""),
                            "id": (inserted or {}).get("id")})
        except Exception as e:
            failed += 1
            results.append({"row": row_no, "ok": False, "issues": [str(e)[:200] or "Could not create this request"]})
    return {"total": len(rows), "created": created, "failed": failed, "results": results}

@app.get("/api/requests/{rid}")
def get_request(rid: int, request: Request):
    scope_vid, _ = vendor_scope(request)
    if LOCAL_MODE:
        for r in _store["truck_requests"]:
            if r["id"] == rid:
                if not _owned_by_vendor(r, scope_vid): raise HTTPException(404, "Not found")
                res = row2d(r)
                res["account_name"] = next((a["name"] for a in _store["accounts"] if a["id"] == r.get("account_id")), "")
                res["department_name"] = next((d["name"] for d in _store["departments"] if d["id"] == r.get("department_id")), "")
                res["origin_port_name"] = next((p["name"] for p in _store["ports"] if p["id"] == r.get("origin_port_id")), "")
                res["destination_port_name"] = next((p["name"] for p in _store["ports"] if p["id"] == r.get("destination_port_id")), "")
                res["status_name"] = next((s["name"] for s in _store["truck_statuses"] if s["id"] == r.get("status_id")), "")
                res["status_color"] = next((s["color"] for s in _store["truck_statuses"] if s["id"] == r.get("status_id")), "")
                res["truck_type_name"] = next((t["name"] for t in _store["truck_types"] if t["id"] == r.get("truck_type_id")), "")
                res["packaging_type_name"] = next((p["name"] for p in _store["packaging_types"] if p["id"] == r.get("packaging_type_id")), "")
                res["attachments"] = [row2d(a) for a in _store["attachments"] if a.get("truck_request_id") == rid]
                _mfm = next((m for m in _store["manifests"] if m.get("truck_request_id") == rid), None)
                res["manifest"] = {"id": _mfm.get("id"), "original_filename": _mfm.get("original_filename"),
                                   "file_size": _mfm.get("file_size", 0), "id_count": len(_mfm.get("ids") or []),
                                   "created_at": _mfm.get("created_at")} if _mfm else None
                if res.get("assigned_truck_id") and res.get("status_id") in (2, 3, 4, 5, 7):
                    peers = [x for x in _store["truck_requests"] if x.get("assigned_truck_id") == res["assigned_truck_id"]]
                    res["trip_id"] = resolve_trip_id(res, peers)
                return _ov_viewer(_request_view_extras(res), request)
        raise HTTPException(404, "Not found")
    item = db_1("""SELECT tr.*, a.name as account_name, d.name as department_name,
        po.name as origin_port_name, pd.name as destination_port_name,
        ts.name as status_name, ts.color as status_color,
        tt.name as truck_type_name, pt.name as packaging_type_name
        FROM truck_requests tr LEFT JOIN accounts a ON tr.account_id=a.id
        LEFT JOIN departments d ON tr.department_id=d.id LEFT JOIN ports po ON tr.origin_port_id=po.id
        LEFT JOIN ports pd ON tr.destination_port_id=pd.id LEFT JOIN truck_statuses ts ON tr.status_id=ts.id
        LEFT JOIN truck_types tt ON tr.truck_type_id=tt.id LEFT JOIN packaging_types pt ON tr.packaging_type_id=pt.id
        WHERE tr.id=%s""", (rid,))
    if not item: raise HTTPException(404, "Not found")
    if not _owned_by_vendor(item, scope_vid): raise HTTPException(404, "Not found")
    item["attachments"] = db_q("SELECT * FROM truck_request_attachments WHERE truck_request_id=%s", (rid,))
    _mrow = db_1("SELECT id, original_filename, file_size, id_count, created_at FROM request_manifests WHERE truck_request_id=%s", (rid,))
    item["manifest"] = _mrow
    if item.get("assigned_truck_id") and item.get("status_id") in (2, 3, 4, 5, 7) and not item.get("trip_id"):
        peers = db_q("""SELECT id, request_number, status_id, drop_sequence, trip_id,
            account_id, assigned_truck_id FROM truck_requests WHERE assigned_truck_id=%s""",
            (item["assigned_truck_id"],))
        item["trip_id"] = resolve_trip_id(item, peers)
    return _ov_viewer(_request_view_extras(row2d(item)), request)

def _ov_viewer(r, request):
    """Whether the person viewing may approve / reject this trip's pending override bags."""
    rv = ((r.get("override_review") or {}).get("review") or {})
    try:
        r["override_can_decide"] = bool(rv) and rv.get("status") == "pending" and _ov_can_decide(get_user(request))
    except Exception:
        r["override_can_decide"] = False
    try:
        if vendor_scope(request)[0] is not None:
            # Vendors do not see internal vendor-switch reasons.
            r["trip_changes"] = []
    except Exception:
        r["trip_changes"] = []
    return r

def _scan_qty_summary(r):
    """Scan counts for the request view, for this request only.

    Pickup: this request's manifest IDs that were scanned (successful) or never
    scanned (no scan), and bags forced through with the override code for this
    request (override). On a multi-drop trip an override bag is not on any manifest,
    so it belongs to the request it was picked up for (single-drop trips) or, once
    unloaded, to the drop where it was unloaded; override bags not tied to a drop
    yet are reported separately (unplaced_override).
    Unloading: bags picked up for this drop that were unloaded (successful /
    override) and those still without an unloading scan (no scan)."""
    rid = r.get("id")
    base = trip_base(r.get("trip_id")) or f"req-{rid}"
    trip_rows = _rows_for_base(base) or [r]
    single = len({x.get("id") for x in trip_rows}) <= 1
    p_scans = _pickup_scans(base)
    expected = _manifest_ids_for(rid) or []
    exp_set = {str(x).lower() for x in expected}
    p_keys = {str(s.get("bag_id") or "").lower() for s in p_scans}
    u_scans = _unload_scans(rid)
    u_keys = {str(s.get("bag_id") or "").lower() for s in u_scans}
    mine = [s for s in p_scans if s.get("request_id") == rid or (single and not s.get("request_id"))]
    ov_all = [s for s in p_scans if (s.get("scan_kind") or "original") == "override"]
    ov_mine = [s for s in ov_all if s.get("request_id") == rid or (single and not s.get("request_id"))
               or (not s.get("request_id") and str(s.get("bag_id") or "").lower() in u_keys)]
    placed = set()
    if not single:
        for x in trip_rows:
            for us in _unload_scans(x.get("id")):
                placed.add(str(us.get("bag_id") or "").lower())
    unplaced = 0 if single else sum(1 for s in ov_all if not s.get("request_id")
                                    and str(s.get("bag_id") or "").lower() not in placed)
    pickup = {
        "started": bool(p_scans) or any(x.get("pickup_scan_closed_at") for x in trip_rows),
        "closed": any(x.get("pickup_scan_closed_at") for x in trip_rows),
        "trip_id": base if not base.startswith("req-") else (r.get("trip_id") or ""),
        "has_manifest": bool(expected),
        "expected": len(expected) if expected else None,
        "successful": (sum(1 for k in exp_set if k in p_keys) if expected
                       else sum(1 for s in mine if (s.get("scan_kind") or "original") != "override")),
        "no_scan": sum(1 for k in exp_set if k not in p_keys) if expected else None,
        "override": len(ov_mine),
        "unplaced_override": unplaced,
    }
    ref = _unload_reference(r, trip_rows)
    unload = {
        "started": bool(u_scans) or bool(r.get("unload_scan_closed_at")),
        "closed": bool(r.get("unload_scan_closed_at")),
        "expected": len(ref),
        "successful": sum(1 for s in u_scans if (s.get("scan_kind") or "original") != "override"),
        "override": sum(1 for s in u_scans if (s.get("scan_kind") or "original") == "override"),
        "no_scan": sum(1 for b in ref if str(b).lower() not in u_keys),
        "scanned_total": len(u_scans),
    }
    return {"pickup": pickup, "unload": unload}

def _request_view_extras(r):
    """Fields the request view popup shows beside the stored columns: truck plate,
    vendor, driver, delivered date and the foul-trip approver's name."""
    _geo_out([r])
    try:
        # Vendor switches / truck type changes made on Vendor Truck Assignment.
        r["trip_changes"] = _trip_changes(r.get("id"))
    except Exception:
        r["trip_changes"] = []
    r["status_history"] = _status_history(r.get("id"))
    if r.get("planned_driver_account_id") and not r.get("driver_account_id"):
        pd = _driver_public(_driver_row(r["planned_driver_account_id"]))
        r["planned_driver"] = pd
    try:
        _ob = trip_base(r.get("trip_id")) or f"req-{r.get('id')}"
        _osc = _pickup_scope([r]) if trip_base(r.get("trip_id")) else None
        r["override_review"] = _ov_state(_ob, _osc, r.get("pickup_scan_key")) if _osc is not None else _ov_state(_ob)
    except Exception:
        r["override_review"] = {"count": 0, "status": "none", "bags": [], "review": None}
    r["plate_number"] = _truck_plate(r.get("assigned_truck_id")) if r.get("assigned_truck_id") else ""
    vid = r.get("vendor_id")
    if not vid and r.get("assigned_truck_id"):
        t = (next((x for x in _store["trucks"] if x["id"] == r["assigned_truck_id"]), None) if LOCAL_MODE
             else db_1("SELECT vendor_id FROM trucks WHERE id=%s", (r["assigned_truck_id"],)))
        vid = (t or {}).get("vendor_id")
    if vid:
        v = (next((x for x in _store["vendors"] if x["id"] == vid), None) if LOCAL_MODE
             else db_1("SELECT name FROM vendors WHERE id=%s", (vid,)))
        r["vendor_name"] = (v or {}).get("name") or ""
    else:
        r["vendor_name"] = ""
    d = _driver_row(r.get("driver_account_id")) if r.get("driver_account_id") else None
    r["driver_username"] = (d or {}).get("username") or ""
    r["driver_name"] = _req_driver_name(r, (d or {}).get("driver_name"))
    r["driver_phone"] = (d or {}).get("driver_phone") or ""
    r["delivered_date"] = (str(r.get("end_unloading_datetime") or ""))[:10]
    appr = r.get("foul_trip_approved_by") or ""
    if appr:
        u = (next((x for x in _store["users"] if x.get("email") == appr), None) if LOCAL_MODE
             else db_1("SELECT name FROM users WHERE email=%s", (appr,)))
        r["foul_trip_approved_by_name"] = (u or {}).get("name") or appr
    else:
        r["foul_trip_approved_by_name"] = ""
    upd = r.get("updated_by") or ""
    if upd:
        uu = (next((x for x in _store["users"] if x.get("email") == upd), None) if LOCAL_MODE
              else db_1("SELECT name FROM users WHERE email=%s", (upd,)))
        r["updated_by_name"] = (uu or {}).get("name") or upd
    else:
        r["updated_by_name"] = ""
    r["updated_at"] = to_gmt8(r.get("updated_at")) if r.get("updated_at") else None
    r["pickup_scan_closed"] = bool(r.get("pickup_scan_closed_at"))
    r["unload_scan_closed"] = bool(r.get("unload_scan_closed_at"))
    r["scan_trip_base"] = trip_base(r.get("trip_id")) or f"req-{r.get('id')}"
    try:
        r["scan_qty"] = _scan_qty_summary(r)
    except Exception:
        r["scan_qty"] = None
    # Revised Qty: the same rule as the Masterlist column, with where the number comes from.
    uc = (r.get("scan_qty") or {}).get("unload", {}).get("scanned_total")
    r["unload_scan_count"] = uc if uc is not None else r.get("unload_scan_count")
    rq, rsrc = _revised_qty_and_source(r)
    r["revised_qty"] = rq
    r["revised_qty_source"] = REVISED_SRC_LABEL[rsrc]
    for k in ("trip_id", "drop_sequence", "late_reason", "unloading_remarks", "pickup_remarks", "special_instructions", "foul_trip_reason",
              "foul_trip_date", "foul_trip_count", "cancellation_date", "final_call_datetime"):
        r.setdefault(k, None)
    for k in ("final_call_datetime", "call_datetime", "customs_cleared_datetime", "foul_trip_approved_at",
              *MILESTONE_FIELDS):
        if r.get(k):
            r[k] = to_gmt8(r[k])
    return r

FID_MAX = 100

def _clean_fid(v):
    """FID (optional free text, max 100 characters)."""
    t = str(v or "").strip()
    if len(t) > FID_MAX:
        raise HTTPException(400, f"FID is too long (max {FID_MAX} characters)")
    return t or None

def _insert_request(user, body):
    """Insert one validated truck request — shared by single create and CSV bulk."""
    rn = gen_req_no()
    booking_date = datetime.now().strftime("%Y-%m-%d")
    if LOCAL_MODE:
        rid = nid("truck_requests")
        req = {"id": rid, "request_number": rn, "requestor_email": user["email"], "requestor_name": user["name"],
            "account_id": body["account_id"], "department_id": body["department_id"],
            "origin_port_id": body["origin_port_id"], "destination_port_id": body["destination_port_id"],
            "pickup_datetime": body.get("pickup_datetime"), "delivery_datetime": body.get("delivery_datetime"),
            "call_datetime": body.get("call_datetime"), "customs_cleared_datetime": body.get("customs_cleared_datetime"),
            "booking_date": booking_date,
            "truck_type_id": body.get("truck_type_id"), "packaging_type_id": body.get("packaging_type_id"),
            "quantity": body.get("quantity", 0), "initial_quantity": body.get("quantity", 0), "weight_kg": body.get("weight_kg", 0), "volume_cbm": body.get("volume_cbm", 0),
            "special_instructions": body.get("special_instructions", ""), "status_id": body.get("status_id", 1),
            "international_mawb": body.get("international_mawb") or "",
            "domestic_mawb": body.get("domestic_mawb") or "",
            "fid": body.get("fid") or None,
            "assigned_truck_id": None, "estimated_cost": body.get("estimated_cost", 0), "actual_cost": 0,
            "vendor_id": None, "final_call_datetime": None, "trip_id": None, "drop_sequence": None,
            "trip_date": None, "arrived_pickup_datetime": None, "start_loading_datetime": None,
            "end_loading_datetime": None, "arrived_dest_datetime": None, "start_unloading_datetime": None,
            "end_unloading_datetime": None, "unloading_remarks": None, "pickup_remarks": None, "foul_trip_reason": None, "foul_trip_count": None,
            "foul_trip_approved_by": None, "foul_trip_approved_at": None,
            "created_at": nows(), "updated_at": nows()}
        _store["truck_requests"].append(req)
        pid = nid("pending_allocations")
        _store["pending_allocations"].append({"id": pid, "truck_request_id": rid, "suggested_truck_id": None, "suggestion_reason": "New request", "is_accepted": None, "allocated_by": None, "allocated_at": None, "created_at": nows()})
        return row2d(req)
    rid = db_i("""INSERT INTO truck_requests (request_number,requestor_email,requestor_name,account_id,department_id,
        origin_port_id,destination_port_id,pickup_datetime,delivery_datetime,call_datetime,customs_cleared_datetime,booking_date,
        truck_type_id,packaging_type_id,quantity,initial_quantity,weight_kg,volume_cbm,special_instructions,status_id,estimated_cost,
        international_mawb,domestic_mawb,fid)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
        (rn, user["email"], user["name"], body["account_id"], body["department_id"],
         body["origin_port_id"], body["destination_port_id"], body.get("pickup_datetime"), body.get("delivery_datetime"),
         body.get("call_datetime"), body.get("customs_cleared_datetime"), booking_date,
         body.get("truck_type_id"), body.get("packaging_type_id"), body.get("quantity", 0), body.get("quantity", 0),
         body.get("weight_kg", 0),
         body.get("volume_cbm", 0), body.get("special_instructions", ""), body.get("status_id", 1), body.get("estimated_cost", 0),
         body.get("international_mawb") or None, body.get("domestic_mawb") or None, body.get("fid") or None))
    db_i("INSERT INTO pending_allocations (truck_request_id,suggestion_reason) VALUES (%s,'New request')", (rid,))
    return db_1("SELECT * FROM truck_requests WHERE id=%s", (rid,))

@app.post("/api/requests")
async def create_request(request: Request):
    try:
        user = get_user(request)
        body = await request.json()
        for f in ("account_id", "department_id", "origin_port_id", "destination_port_id", "packaging_type_id"):
            if not body.get(f): raise HTTPException(400, f"{f} required")
        if body.get("quantity", 0) <= 0: raise HTTPException(400, "Quantity must be greater than 0")
        if not str(body.get("call_datetime") or "").strip():
            raise HTTPException(400, "Initial Call datetime (TBC) is required")
        if body.get("origin_port_id") == body.get("destination_port_id"):
            raise HTTPException(400, "Origin port cannot be the same as destination port")
        try: acc_ok = _account_is_active(int(body.get("account_id")))
        except (TypeError, ValueError): acc_ok = None
        if acc_ok is None: raise HTTPException(400, "Account not found in Master Library")
        if acc_ok is False: raise HTTPException(400, "This account is inactive - pick an active account (Master Library > Accounts)")
        body["fid"] = _clean_fid(body.get("fid"))
        return _insert_request(user, body)

    except HTTPException:
        raise
    except Exception as e:
        print(f"CREATE REQUEST ERROR: {e}")
        import traceback; traceback.print_exc()
        raise HTTPException(500, str(e))

def _status_row(rid):
    if LOCAL_MODE:
        x = next((x for x in _store["truck_requests"] if x["id"] == rid), None)
        return dict(x) if x else None
    return db_1("SELECT status_id, driver_account_id, assigned_truck_id, vendor_id FROM truck_requests WHERE id=%s", (rid,))

def _status_of(rid):
    x = _status_row(rid)
    return x.get("status_id") if x else None

@app.put("/api/requests/{rid}")
async def update_request(rid: int, request: Request):
    user = get_user(request)
    prev = _status_row(rid) or {}
    before = prev.get("status_id")
    res = await _update_request_core(rid, request)
    after = _status_of(rid)
    if after != before:
        _log_status(rid, before, after, "Masterlist edit", user.get("email", ""))
    plan = getattr(request.state, "tt_sync", None)
    if plan:
        # Same truck type for every open request on the trip, and re-priced for it.
        _sync_trip_truck_type(rid, plan[0], plan[1], user.get("email", ""))
        res = (row2d(next((x for x in _store["truck_requests"] if x["id"] == rid), None)) if LOCAL_MODE
               else db_1("SELECT * FROM truck_requests WHERE id=%s", (rid,)))
    _alert_status_change(user, rid, prev)
    return res

TRIP_OPEN_STATUSES = (2, 3, 6)   # Allocated, In Transit, On Hold

def _plan_truck_type_change(rid, body):
    """Truck type rules on Edit. Returns (trip base, new truck type) when the change has to be
    copied to the other requests on the same trip, else None. Raises when not allowed:
    once a driver / fleet account is assigned to the trip the truck type is locked until
    the driver is removed (Vendor Truck Assignment)."""
    if "truck_type_id" not in body or body.get("status_id") in (1, "1"):
        return None
    cur = (next((x for x in _store["truck_requests"] if x["id"] == rid), None) if LOCAL_MODE
           else db_1("SELECT id, trip_id, status_id, truck_type_id, driver_account_id FROM truck_requests WHERE id=%s", (rid,)))
    if not cur:
        return None
    new_tt = body.get("truck_type_id")
    try:
        new_tt = int(new_tt) if new_tt not in (None, "") else None
    except (TypeError, ValueError):
        raise HTTPException(400, "Invalid truck type")
    if new_tt is None and cur.get("truck_type_id") and cur.get("status_id") in (4, 5, 7):
        body.pop("truck_type_id", None)   # an empty box never wipes the truck type of a finished request
        return None
    body["truck_type_id"] = new_tt
    if new_tt == cur.get("truck_type_id"):
        return None
    if cur.get("status_id") not in TRIP_OPEN_STATUSES:
        return None   # Pending (no trip yet) or a closed request: just this request
    base = trip_base(cur.get("trip_id"))
    peers = [r for r in _rows_for_base(base) if r.get("status_id") in TRIP_OPEN_STATUSES] if base else []
    if cur.get("driver_account_id") or any(p.get("driver_account_id") for p in peers):
        raise HTTPException(400, "The truck type cannot be changed after a driver / fleet account is assigned to the trip"
                                 " - remove the driver first (Vendor Truck Assignment), then change it")
    if cur.get("status_id") == 3:
        raise HTTPException(400, "The truck type cannot be changed while the trip is In Transit")
    if new_tt is None:
        raise HTTPException(400, "A request on a trip needs a truck type")
    return (base, new_tt) if base else None

def _sync_trip_truck_type(rid, base, new_tt, email):
    """Give every open request on the trip the new truck type, then re-price the trip."""
    if LOCAL_MODE:
        rows = [x for x in _store["truck_requests"] if x.get("trip_id") and trip_base(x["trip_id"]) == base
                and x.get("status_id") in TRIP_OPEN_STATUSES]
    else:
        rows = [r for r in db_q("""SELECT id, trip_id, status_id, truck_type_id, vendor_id, assigned_truck_id,
            drop_sequence, origin_port_id, destination_port_id, booking_date FROM truck_requests
            WHERE trip_id=%s OR trip_id LIKE %s""", (base, f"{base}-%"))
            if trip_base(r.get("trip_id")) == base and r.get("status_id") in TRIP_OPEN_STATUSES]
    if not rows:
        return
    stamp = nows()
    for r in rows:
        if r["id"] == rid or r.get("truck_type_id") == new_tt:
            continue
        if LOCAL_MODE:
            r["truck_type_id"] = new_tt; r["updated_at"] = stamp
            if email: r["updated_by"] = email
        else:
            db_x("UPDATE truck_requests SET truck_type_id=%s, updated_at=%s, updated_by=%s WHERE id=%s",
                 (new_tt, stamp, email or None, r["id"]))
        r["truck_type_id"] = new_tt
    for r in rows:
        r["truck_type_id"] = new_tt
    primary = min(rows, key=lambda r: (r.get("drop_sequence") or 99, r.get("id"))).get("destination_port_id")
    trucks = set()
    for r in rows:
        if r.get("assigned_truck_id"):
            trucks.add(r["assigned_truck_id"]); continue
        if not r.get("vendor_id"):
            continue
        cost = _trip_estimated_cost(r, r.get("drop_sequence"), primary) or 0
        if LOCAL_MODE:
            r["estimated_cost"] = cost
        else:
            db_x("UPDATE truck_requests SET estimated_cost=%s WHERE id=%s", (cost, r["id"]))
    for t in trucks:
        recalculate_trip_rates(t)

def _alert_status_change(user, rid, prev):
    """Google Chat: someone moved this request to Foul Trip or Cancelled. A vendor user is
    named by the vendor; an internal user (any non-vendor role) by their own name."""
    prev = prev or {}
    after = _status_of(rid)
    if after == prev.get("status_id") or after not in (5, 7):
        return
    by = None if is_vendor_role((user or {}).get("role", "")) else \
        ((user or {}).get("name") or (user or {}).get("email") or "internal user")
    alert_request("foul_trip" if after == 7 else "cancelled", rid, _alert_before(prev), by)

async def _update_request_core(rid: int, request: Request):
    user = get_user(request)
    body = await request.json()
    body["updated_by"] = user.get("email", "")
    body["updated_at"] = nows()
    if any(k in body for k in ("actual_cost",) + BULK_COST_FIELDS):
        body["cost_updated_by"] = user.get("email", "")
        body["cost_updated_at"] = nows()
    if is_vendor_role(user.get("role", "")):
        for k in ("account_id", "department_id", "origin_port_id", "destination_port_id",
                  "international_mawb", "domestic_mawb", "fid", "call_datetime",
                  "customs_cleared_datetime", "final_call_datetime"):
            body.pop(k, None)
        if body.get("status_id") is not None:
            try:
                want = int(body.get("status_id"))
            except (TypeError, ValueError):
                want = None
            if want == 1:
                cur_row = (next((x for x in _store["truck_requests"] if x["id"] == rid), None) if LOCAL_MODE
                           else db_1("SELECT status_id FROM truck_requests WHERE id=%s", (rid,)))
                if cur_row and cur_row.get("status_id") != 1:
                    raise HTTPException(403, "Vendor roles cannot move a request back to Pending")
    if "actual_cost" in body:
        # A Foul Trip never carries an Actual Cost (it is charged through the Foul Trip Cost).
        tgt = body.get("status_id")
        if tgt is None:
            cr = (next((x for x in _store["truck_requests"] if x["id"] == rid), None) if LOCAL_MODE
                  else db_1("SELECT status_id FROM truck_requests WHERE id=%s", (rid,)))
            tgt = cr.get("status_id") if cr else None
        try: tgt = int(tgt) if tgt is not None else None
        except (TypeError, ValueError): tgt = None
        if tgt == 7:
            body["actual_cost"] = 0
    for k in ("truck_type_id", "assigned_truck_id"):
        if k in body and body[k] in (0, "0", ""):
            body[k] = None
    request.state.tt_sync = _plan_truck_type_change(rid, body)
    if "fid" in body:
        body["fid"] = _clean_fid(body.get("fid"))
    if "quantity" in body:
        # Edit shows the Revised Qty in the Qty box. Saving it unchanged keeps the
        # current source (manifest / unloading); a different number is a manual
        # amendment that overrides them until the next manifest or unloading scan.
        cur = _rev_row(rid)
        try:
            new_q = int(float(body.get("quantity")))
        except (TypeError, ValueError):
            raise HTTPException(400, "Qty must be a whole number")
        if new_q < 0:
            raise HTTPException(400, "Qty cannot be negative")
        if cur is not None and new_q == _revised_qty(cur):
            body.pop("quantity")
        else:
            body["quantity"] = new_q
            body["revised_qty_src"] = "manual"
    fields = ("account_id", "department_id", "origin_port_id", "destination_port_id", "pickup_datetime",
              "delivery_datetime", "call_datetime", "customs_cleared_datetime", "booking_date",
              "final_call_datetime", "truck_type_id", "packaging_type_id", "quantity", "weight_kg", "volume_cbm",
              "special_instructions", "international_mawb", "domestic_mawb", "fid", "status_id",
              "assigned_truck_id", "estimated_cost", "actual_cost",
              "trip_date", "arrived_pickup_datetime", "start_loading_datetime", "end_loading_datetime",
              "arrived_dest_datetime", "start_unloading_datetime", "end_unloading_datetime", "foul_trip_reason",
              "foul_trip_date", "cancellation_date", "foul_trip_count",
              "toll_fee", "management_fee", "fuel", "parking", "miscellaneous", "manpower", "toll",
              "welfare", "wh_rental", "toll_fee_easytrip", "toll_fee_autosweep",
              "drop_sequence", "updated_by", "cost_updated_by", "cost_updated_at", "updated_at",
              "revised_qty_src")
    new_status = body.get("status_id")
    if new_status == 4:
        # Milestones the page did not send (unchanged ones) are taken from the request itself.
        _curm = (row2d(next((x for x in _store["truck_requests"] if x["id"] == rid), None)) if LOCAL_MODE
                 else db_1("SELECT " + ",".join(MILESTONE_FIELDS) + " FROM truck_requests WHERE id=%s", (rid,))) or {}
        validate_delivered_chronology({f: (body[f] if f in body else _curm.get(f)) for f in MILESTONE_FIELDS})
    # Foul Trip Count Confirmation: compulsory (1 or 2) the moment a request becomes a
    # Foul Trip, and any count that is supplied at any time must be 1 or 2.
    if "foul_trip_count" in body:
        raw_cnt = body.get("foul_trip_count")
        if raw_cnt is None or str(raw_cnt).strip() == "":
            body["foul_trip_count"] = None
        else:
            try:
                cnt_val = int(str(raw_cnt).strip())
            except ValueError:
                raise HTTPException(400, "Foul Trip Count Confirmation must be 1 or 2")
            if cnt_val not in (1, 2):
                raise HTTPException(400, "Foul Trip Count Confirmation must be 1 or 2")
            body["foul_trip_count"] = cnt_val
    if new_status == 1:
        # Back to Pending: the request leaves its trip completely. Nothing of the old trip may
        # stay on it - a driver left behind would see the request in their scanning app again
        # when it is allocated to another vendor (e.g. ACTS-00266 in an 11ELEVEN driver's app).
        _cur = (row2d(next((x for x in _store["truck_requests"] if x["id"] == rid), None)) if LOCAL_MODE
                else db_1("SELECT * FROM truck_requests WHERE id=%s", (rid,)))
        if _cur and _cur.get("status_id") not in (None, 1):
            validate_status_transition(_cur.get("status_id"), 1)
            started = [MILESTONE_LABEL[m] for m in MILESTONE_FIELDS if _cur.get(m)]
            if started or _cur.get("pickup_scan_closed_at"):
                raise HTTPException(400, f"The driver has already started this trip ({started[0] if started else 'pickup scan ended'})"
                                         " - remove the driver first (Remove driver on the Masterlist), then set it back to Pending")
            for m in MILESTONE_FIELDS:
                body.pop(m, None)
            _clear_trip_exec([_cur], (request.headers.get("X-Forwarded-Email", "") or None))
    foul_touched = any(k in body for k in ("foul_trip_date", "foul_trip_reason", "foul_trip_count"))
    cur_row = None
    if new_status in (5, 7) or foul_touched:
        if LOCAL_MODE:
            cur_row = next((x for x in _store["truck_requests"] if x["id"] == rid), None)
        else:
            cur_row = db_1("SELECT status_id, foul_trip_date, foul_trip_reason, foul_trip_count FROM truck_requests WHERE id=%s", (rid,))
        cur_status = cur_row.get("status_id") if cur_row else None
        if new_status in (5, 7) and cur_status != new_status:
            if new_status == 7:
                if not (str(body.get("foul_trip_date") or "").strip()):
                    raise HTTPException(400, "Foul Trip Date is required when status is Foul Trip")
                if not (str(body.get("foul_trip_reason") or "").strip()):
                    raise HTTPException(400, "Foul Trip Reason is required when status is Foul Trip")
                if body.get("foul_trip_count") not in (1, 2):
                    raise HTTPException(400, "Foul Trip Count Confirmation (1 or 2) is required when status is Foul Trip")
            if new_status == 5:
                if not (str(body.get("cancellation_date") or "").strip()):
                    raise HTTPException(400, "Cancellation Date is required when status is Cancelled")
    # A green-tick approval only ever covers the foul trip as it stood when it was given:
    # entering Foul Trip, changing its date / reason / count afterwards, or leaving the status
    # withdraws it — so the trip has to be reviewed again before it counts on Cost Analysis.
    reset_approval = False
    if cur_row is not None:
        cur_status = cur_row.get("status_id")
        eff_status = new_status if new_status is not None else cur_status
        if eff_status != cur_status:
            reset_approval = True
        elif eff_status == 7:
            for k in ("foul_trip_date", "foul_trip_reason", "foul_trip_count"):
                if k in body and str(body.get(k) or "").strip() != str(cur_row.get(k) or "").strip():
                    reset_approval = True
    if LOCAL_MODE:
        for r in _store["truck_requests"]:
            if r["id"] == rid:
                old_status = r.get("status_id")
                if new_status and old_status: validate_status_transition(old_status, new_status)
                for k in fields:
                    if k in body: r[k] = body[k]
                if new_status in (4, 5, 7) and r.get("assigned_truck_id"):
                    peers = [x for x in _store["truck_requests"] if x.get("assigned_truck_id") == r["assigned_truck_id"]]
                    _ensure_trip_id_before_terminal(r, peers)
                if new_status == 1:
                    old_tid = r.get("assigned_truck_id")
                    old_base = trip_base(r.get("trip_id"))
                    reverted_seq = r.get("drop_sequence")
                    r["assigned_truck_id"] = None
                    r["drop_sequence"] = None
                    r["trip_id"] = None
                    r["estimated_cost"] = 0
                    r["actual_cost"] = 0
                    r["truck_type_id"] = None
                    r["vendor_id"] = None
                    r["final_call_datetime"] = None
                    has_pa = any(pa["truck_request_id"] == rid and pa.get("is_accepted") is None for pa in _store["pending_allocations"])
                    if not has_pa:
                        pid = nid("pending_allocations")
                        _store["pending_allocations"].append({"id": pid, "truck_request_id": rid, "suggested_truck_id": None, "suggestion_reason": "Reverted to pending", "is_accepted": None, "allocated_by": None, "allocated_at": None, "created_at": nows()})
                    # Drop numbers belong to the trip, not the truck: only this trip closes up.
                    if old_base:
                        resequence_trip_if_freed(old_base)
                    if old_tid:
                        freeze_trip_ids_on_truck(old_tid)
                        remaining = [x for x in _store["truck_requests"] if x.get("assigned_truck_id") == old_tid and x.get("status_id") not in (4, 5, 7)]
                        if not remaining:
                            for t in _store["trucks"]:
                                if t["id"] == old_tid: t["status"] = "available"; break
                        else:
                            recalculate_trip_rates(old_tid)
                if new_status == 4 and r.get("assigned_truck_id"):
                    if r.get("actual_cost", 0) == 0: r["actual_cost"] = r.get("estimated_cost", 0)
                    tid = r["assigned_truck_id"]
                    archive_truck_requests(tid, request.headers.get("X-Forwarded-Email", ""))
                    remaining = [x for x in _store["truck_requests"] if x.get("assigned_truck_id") == tid and x.get("status_id") not in (4, 5, 7)]
                    if not remaining:
                        for t in _store["trucks"]:
                            if t["id"] == tid: t["status"] = "available"; break
                        for x in _store["truck_requests"]:
                            if x.get("assigned_truck_id") == tid and x.get("status_id") not in (4, 5, 7): x["assigned_truck_id"] = None
                    else:
                        recalculate_trip_rates(tid)
                if new_status == 5 and r.get("assigned_truck_id"):
                    tid = r["assigned_truck_id"]
                    archive_truck_requests(tid, request.headers.get("X-Forwarded-Email", ""))
                    remaining = [x for x in _store["truck_requests"] if x.get("assigned_truck_id") == tid and x.get("status_id") not in (4, 5, 7)]
                    if not remaining:
                        for t in _store["trucks"]:
                            if t["id"] == tid: t["status"] = "available"; break
                    else:
                        recalculate_trip_rates(tid)
                if new_status == 7:
                    if r.get("estimated_cost", 0) == 0 and r.get("assigned_truck_id"):
                        truck = next((t for t in _store["trucks"] if t["id"] == r["assigned_truck_id"]), None)
                        if truck:
                            tt_id = r.get("truck_type_id") or truck.get("truck_type_id")
                            card, est, _ = price_request(r, truck.get("vendor_id"), tt_id, trip_primary_dest(r))
                            if card: r["estimated_cost"] = est
                    # A Foul Trip has no Actual Cost - it is charged through the Foul Trip Cost.
                    r["actual_cost"] = 0
                    _store["pending_allocations"] = [p for p in _store["pending_allocations"] if p.get("truck_request_id") != rid or p.get("is_accepted") is not None]
                    tid = r.get("assigned_truck_id")
                    if tid:
                        archive_truck_requests(tid, request.headers.get("X-Forwarded-Email", ""))
                        remaining = [x for x in _store["truck_requests"] if x.get("assigned_truck_id") == tid and x.get("status_id") not in (4, 5, 7)]
                        if not remaining:
                            for t in _store["trucks"]:
                                if t["id"] == tid: t["status"] = "available"; break
                        else:
                            recalculate_trip_rates(tid)
                if reset_approval:
                    r["foul_trip_approved_by"] = None
                    r["foul_trip_approved_at"] = None
                if any(k in body for k in ("destination_port_id", "status_id", "drop_sequence")) and r.get("trip_id"):
                    reletter_trip(trip_base(r["trip_id"]))   # stops may have split / joined
                return row2d(r)
        raise HTTPException(404, "Not found")
    sets, params = [], []
    for k in fields:
        if k in body: sets.append(f"{k}=%s"); params.append(body[k])
    if reset_approval:
        sets.extend(["foul_trip_approved_by=NULL", "foul_trip_approved_at=NULL"])
    if not sets: raise HTTPException(400, "Nothing to update")
    if new_status:
        cur = db_1("SELECT status_id FROM truck_requests WHERE id=%s", (rid,))
        if cur and cur.get("status_id"): validate_status_transition(cur["status_id"], new_status)
    params.append(rid)
    db_x(f"UPDATE truck_requests SET {','.join(sets)} WHERE id=%s", tuple(params))
    if new_status in (4, 5, 7):
        cur2 = db_1("SELECT id, request_number, status_id, drop_sequence, trip_id, account_id, assigned_truck_id FROM truck_requests WHERE id=%s", (rid,))
        if cur2 and cur2.get("assigned_truck_id") and not cur2.get("trip_id"):
            peers = db_q("""SELECT id, request_number, status_id, drop_sequence, trip_id,
                account_id, assigned_truck_id FROM truck_requests WHERE assigned_truck_id=%s""",
                (cur2["assigned_truck_id"],))
            _ensure_trip_id_before_terminal(cur2, peers)
            if cur2.get("trip_id"):
                db_x("UPDATE truck_requests SET trip_id=%s WHERE id=%s AND trip_id IS NULL", (cur2["trip_id"], rid))
    if new_status == 1:
        req = db_1("SELECT assigned_truck_id, drop_sequence, trip_id FROM truck_requests WHERE id=%s", (rid,))
        old_tid = req.get("assigned_truck_id") if req else None
        old_base = trip_base(req.get("trip_id")) if req else None
        reverted_seq = req.get("drop_sequence") if req else None
        db_x("""UPDATE truck_requests SET assigned_truck_id=NULL, drop_sequence=NULL, trip_id=NULL,
            estimated_cost=0, actual_cost=0, truck_type_id=NULL, vendor_id=NULL, final_call_datetime=NULL
            WHERE id=%s""", (rid,))
        # Drop numbers belong to the trip, not the truck: only this trip closes up.
        if old_base:
            resequence_trip_if_freed(old_base)
        if old_tid:
            freeze_trip_ids_on_truck(old_tid)
            remaining = db_1("SELECT COUNT(*) as c FROM truck_requests WHERE assigned_truck_id=%s AND status_id NOT IN (4,5,7)", (old_tid,))
            if remaining and remaining.get("c", 0) == 0:
                db_x("UPDATE trucks SET status='available' WHERE id=%s", (old_tid,))
            else:
                recalculate_trip_rates(old_tid)
        existing = db_1("SELECT id FROM pending_allocations WHERE truck_request_id=%s AND is_accepted IS NULL", (rid,))
        if not existing:
            db_i("INSERT INTO pending_allocations (truck_request_id,suggestion_reason) VALUES (%s,'Reverted to pending')", (rid,))
    if new_status == 4:
        db_x("UPDATE truck_requests SET actual_cost=estimated_cost WHERE id=%s AND actual_cost=0", (rid,))
        req = db_1("SELECT assigned_truck_id FROM truck_requests WHERE id=%s", (rid,))
        if req and req.get("assigned_truck_id"):
            email = request.headers.get("X-Forwarded-Email", "")
            archive_truck_requests(req["assigned_truck_id"], email)
            remaining = db_1("SELECT COUNT(*) as c FROM truck_requests WHERE assigned_truck_id=%s AND status_id NOT IN (4,5,7)", (req["assigned_truck_id"],))
            if remaining and remaining.get("c", 0) == 0:
                db_x("UPDATE trucks SET status='available' WHERE id=%s", (req["assigned_truck_id"],))
                db_x("UPDATE truck_requests SET assigned_truck_id=NULL WHERE assigned_truck_id=%s AND status_id NOT IN (4,5,7)", (req["assigned_truck_id"],))
            else:
                recalculate_trip_rates(req["assigned_truck_id"])
    if new_status == 5:
        req = db_1("SELECT assigned_truck_id FROM truck_requests WHERE id=%s", (rid,))
        if req and req.get("assigned_truck_id"):
            email = request.headers.get("X-Forwarded-Email", "")
            archive_truck_requests(req["assigned_truck_id"], email)
            remaining = db_1("SELECT COUNT(*) as c FROM truck_requests WHERE assigned_truck_id=%s AND status_id NOT IN (4,5,7)", (req["assigned_truck_id"],))
            if remaining and remaining.get("c", 0) == 0:
                db_x("UPDATE trucks SET status='available' WHERE id=%s", (req["assigned_truck_id"],))
            else:
                recalculate_trip_rates(req["assigned_truck_id"])
    if new_status == 7:
        db_x("DELETE FROM pending_allocations WHERE truck_request_id=%s AND is_accepted IS NULL", (rid,))
        req = db_1("SELECT id, assigned_truck_id, drop_sequence, estimated_cost, actual_cost, origin_port_id, destination_port_id, truck_type_id, booking_date FROM truck_requests WHERE id=%s", (rid,))
        if req and req.get("assigned_truck_id"):
            if not req.get("estimated_cost"):
                truck = db_1("SELECT vendor_id, truck_type_id FROM trucks WHERE id=%s", (req["assigned_truck_id"],))
                if truck:
                    tt_id = req.get("truck_type_id") or truck.get("truck_type_id")
                    full = db_1("SELECT id, trip_id, drop_sequence, origin_port_id, destination_port_id, booking_date FROM truck_requests WHERE id=%s", (rid,))
                    card, est, _ = price_request(full, truck["vendor_id"], tt_id, trip_primary_dest(full))
                    if card and est: db_x("UPDATE truck_requests SET estimated_cost=%s WHERE id=%s", (est, rid))
            # A Foul Trip has no Actual Cost - it is charged through the Foul Trip Cost.
            db_x("UPDATE truck_requests SET actual_cost=0 WHERE id=%s", (rid,))
            email = request.headers.get("X-Forwarded-Email", "")
            archive_truck_requests(req["assigned_truck_id"], email)
            remaining = db_1("SELECT COUNT(*) as c FROM truck_requests WHERE assigned_truck_id=%s AND status_id NOT IN (4,5,7)", (req["assigned_truck_id"],))
            if remaining and remaining.get("c", 0) == 0:
                db_x("UPDATE trucks SET status='available' WHERE id=%s", (req["assigned_truck_id"],))
            else:
                recalculate_trip_rates(req["assigned_truck_id"])
        else:
            db_x("UPDATE truck_requests SET actual_cost=0 WHERE id=%s", (rid,))
    if any(k in body for k in ("destination_port_id", "status_id", "drop_sequence")):
        _tr = db_1("SELECT trip_id FROM truck_requests WHERE id=%s", (rid,)) or {}
        if _tr.get("trip_id"):
            reletter_trip(trip_base(_tr["trip_id"]))   # stops may have split / joined
    return db_1("SELECT * FROM truck_requests WHERE id=%s", (rid,))

# ---------------------------------------------------------------------------
# Foul Trip Approval: the green tick that lets a foul trip into Cost Analysis
# ---------------------------------------------------------------------------

@app.post("/api/requests/{rid}/approve-foul-trip")
def approve_foul_trip(rid: int, request: Request):
    """Admin green tick: records who reviewed a Foul Trip and when."""
    user = require_admin(request)
    email = user.get("email", "")
    stamp = nows()
    if LOCAL_MODE:
        for r in _store["truck_requests"]:
            if r["id"] == rid:
                if r.get("status_id") != 7:
                    raise HTTPException(400, "Only Foul Trip requests can be approved")
                if r.get("foul_trip_count") not in (1, 2):
                    raise HTTPException(400, "Foul Trip Count Confirmation (1 or 2) is required before approval")
                r["foul_trip_approved_by"] = email
                r["foul_trip_approved_at"] = stamp
                return row2d(r)
        raise HTTPException(404, "Not found")
    row = db_1("SELECT id, status_id, foul_trip_count FROM truck_requests WHERE id=%s", (rid,))
    if not row: raise HTTPException(404, "Not found")
    if row.get("status_id") != 7:
        raise HTTPException(400, "Only Foul Trip requests can be approved")
    if int(row.get("foul_trip_count") or 0) not in (1, 2):
        raise HTTPException(400, "Foul Trip Count Confirmation (1 or 2) is required before approval")
    db_x("UPDATE truck_requests SET foul_trip_approved_by=%s, foul_trip_approved_at=%s WHERE id=%s",
         (email, stamp, rid))
    return db_1("SELECT * FROM truck_requests WHERE id=%s", (rid,))

@app.get("/api/foul-trip-review")
def foul_trip_review(request: Request):
    require_admin(request)
    if LOCAL_MODE:
        rows = [row2d(r) for r in _store["truck_requests"] if r.get("status_id") == 7]
        pcache = {}
        for r in rows:
            r["account_name"] = next((a["name"] for a in _store["accounts"] if a["id"] == r.get("account_id")), "")
            r["department_name"] = next((d["name"] for d in _store["departments"] if d["id"] == r.get("department_id")), "")
            r["origin_port_name"] = next((p["name"] for p in _store["ports"] if p["id"] == r.get("origin_port_id")), "")
            r["destination_port_name"] = next((p["name"] for p in _store["ports"] if p["id"] == r.get("destination_port_id")), "")
            r["status_name"] = next((s["name"] for s in _store["truck_statuses"] if s["id"] == r.get("status_id")), "")
            r["status_color"] = next((s["color"] for s in _store["truck_statuses"] if s["id"] == r.get("status_id")), "")
            truck = next((t for t in _store["trucks"] if t["id"] == r.get("assigned_truck_id")), None)
            tt_id = r.get("truck_type_id") or (truck.get("truck_type_id") if truck else None)
            r["truck_type_name"] = next((t["name"] for t in _store["truck_types"] if t["id"] == tt_id), "")
            r["vendor_name"] = next((v["name"] for v in _store["vendors"] if v["id"] == (truck.get("vendor_id") if truck else r.get("vendor_id"))), "")
            r["plate_number"] = truck.get("plate_number", "") if truck else ""
            truck_reqs = [x for x in _store["truck_requests"] if x.get("assigned_truck_id") == r.get("assigned_truck_id")] if r.get("assigned_truck_id") else []
            r["trip_id"] = resolve_trip_id(r, truck_reqs) if truck_reqs else (r.get("trip_id") or None)
            appr = next((u for u in _store["users"] if u.get("email") == r.get("foul_trip_approved_by")), None)
            r["foul_trip_approved_by_name"] = appr.get("name", "") if appr else (r.get("foul_trip_approved_by") or "")
            r["foul_trip_approved_by_email"] = r.get("foul_trip_approved_by") or ""
            # Rate/Trip, Foul Trip % and Foul Trip Cost — same maths as Cost Analysis
            rate, base, basis = price_request(r, (truck or {}).get("vendor_id") or r.get("vendor_id"), tt_id,
                                              trip_primary_dest(r, pcache))
            if not rate:
                base = r.get("estimated_cost") or 0
            r["rate_per_trip"] = base or None
            r["rate_basis"] = basis
            r["foul_trip_pct"] = (rate or {}).get("foul_trip_pct")
            r["foul_trip_cost"] = foul_fuel_costs(rate, base, 7, r.get("foul_trip_count"))[0]
        add_distances_to_requests(rows, get_port_coords_map())
        rows.sort(key=lambda x: (str(x.get("foul_trip_date") or ""), x.get("id") or 0), reverse=True)
        return {"items": rows,
                "pending": sum(1 for r in rows if not r.get("foul_trip_approved_by")),
                "approved": sum(1 for r in rows if r.get("foul_trip_approved_by"))}
    rows = db_q("""SELECT tr.*, a.name as account_name, d.name as department_name,
        po.name as origin_port_name, pd.name as destination_port_name,
        ts.name as status_name, ts.color as status_color,
        COALESCE(tt.name, ttt.name) as truck_type_name, COALESCE(v.name, vv.name) as vendor_name,
        tk.plate_number, COALESCE(fa.name, tr.foul_trip_approved_by) as foul_trip_approved_by_name,
        tr.foul_trip_approved_by as foul_trip_approved_by_email,
        tk.vendor_id as rate_vendor_id, tk.truck_type_id as rate_truck_type_id
        FROM truck_requests tr
        LEFT JOIN accounts a ON tr.account_id=a.id LEFT JOIN departments d ON tr.department_id=d.id
        LEFT JOIN ports po ON tr.origin_port_id=po.id LEFT JOIN ports pd ON tr.destination_port_id=pd.id
        LEFT JOIN truck_statuses ts ON tr.status_id=ts.id LEFT JOIN truck_types tt ON tr.truck_type_id=tt.id
        LEFT JOIN trucks tk ON tr.assigned_truck_id=tk.id LEFT JOIN vendors v ON tk.vendor_id=v.id
        LEFT JOIN vendors vv ON tr.vendor_id=vv.id LEFT JOIN truck_types ttt ON tk.truck_type_id=ttt.id
        LEFT JOIN users fa ON tr.foul_trip_approved_by=fa.email
        WHERE tr.status_id=7 ORDER BY tr.foul_trip_date DESC, tr.id DESC""", ())
    rate_cache, pcache = {}, {}
    for i in rows:
        if i.get("assigned_truck_id"):
            truck_reqs = db_q("""SELECT id, request_number, status_id, drop_sequence, trip_id,
                account_id, assigned_truck_id FROM truck_requests WHERE assigned_truck_id=%s""",
                (i["assigned_truck_id"],))
            i["trip_id"] = resolve_trip_id(i, truck_reqs)
        else:
            i["trip_id"] = i.get("trip_id") or None
        i["foul_trip_approved_by_email"] = i.get("foul_trip_approved_by") or ""
        # Rate/Trip, Foul Trip % and Foul Trip Cost — same maths as Cost Analysis
        rate, base, basis = price_request(i, i.get("rate_vendor_id") or i.get("vendor_id"),
                                          i.get("truck_type_id") or i.get("rate_truck_type_id"),
                                          trip_primary_dest(i, pcache), rate_cache)
        if not rate:
            base = i.get("estimated_cost") or 0
        i["rate_per_trip"] = base or None
        i["rate_basis"] = basis
        i["foul_trip_pct"] = (rate or {}).get("foul_trip_pct")
        i["foul_trip_cost"] = foul_fuel_costs(rate, base, 7, i.get("foul_trip_count"))[0]
    add_distances_to_requests(rows, get_port_coords_map())
    return {"items": rows,
            "pending": sum(1 for r in rows if not r.get("foul_trip_approved_by")),
            "approved": sum(1 for r in rows if r.get("foul_trip_approved_by"))}

# "Clear All" (DELETE /api/requests/clear-all) was removed on purpose: it wiped every
# request in production by accident. Do not bring back a bulk delete of requests.

@app.delete("/api/requests/{rid}")
def delete_request(rid: int, request: Request):
    get_user(request)
    if LOCAL_MODE:
        req = next((r for r in _store["truck_requests"] if r["id"] == rid), None)
        if not req: raise HTTPException(404, "Not found")
        if req.get("status_id") and req["status_id"] != 1: raise HTTPException(400, "Only pending requests can be deleted")
        truck_id = req.get("assigned_truck_id")
        reverted_seq = req.get("drop_sequence")
        _store["truck_requests"] = [r for r in _store["truck_requests"] if r["id"] != rid]
        for a in [a for a in _store["attachments"] if a.get("truck_request_id") == rid]:
            _delete_att_file(a.get("storage_path", ""))
        _store["attachments"] = [a for a in _store["attachments"] if a.get("truck_request_id") != rid]
        _store["pending_allocations"] = [p for p in _store["pending_allocations"] if p.get("truck_request_id") != rid]
        if truck_id:
            if reverted_seq:
                for x in _store["truck_requests"]:
                    if x.get("assigned_truck_id") == truck_id and x.get("drop_sequence") is not None and x["drop_sequence"] > reverted_seq:
                        x["drop_sequence"] -= 1
            remaining = [x for x in _store["truck_requests"] if x.get("assigned_truck_id") == truck_id and x.get("status_id") not in (4, 5, 7)]
            if not remaining:
                for t in _store["trucks"]:
                    if t["id"] == truck_id: t["status"] = "available"; break
            else:
                freeze_trip_ids_on_truck(truck_id)
                recalculate_trip_rates(truck_id)
        return {"ok": True}
    req = db_1("SELECT assigned_truck_id, drop_sequence, status_id FROM truck_requests WHERE id=%s", (rid,))
    if not req: raise HTTPException(404, "Not found")
    if req.get("status_id") and req["status_id"] != 1: raise HTTPException(400, "Only pending requests can be deleted")
    truck_id = req.get("assigned_truck_id")
    reverted_seq = req.get("drop_sequence")
    if reverted_seq:
        db_x("UPDATE truck_requests SET drop_sequence=drop_sequence-1 WHERE assigned_truck_id=%s AND drop_sequence>%s", (truck_id, reverted_seq))
    for a in db_q("SELECT storage_path FROM truck_request_attachments WHERE truck_request_id=%s", (rid,)):
        _delete_att_file(a.get("storage_path", ""))
    db_x("DELETE FROM truck_requests WHERE id=%s", (rid,))
    if truck_id:
        remaining = db_1("SELECT COUNT(*) as c FROM truck_requests WHERE assigned_truck_id=%s AND status_id NOT IN (4,5,7)", (truck_id,))
        if remaining and remaining.get("c", 0) == 0:
            db_x("UPDATE trucks SET status='available' WHERE id=%s", (truck_id,))
        else:
            freeze_trip_ids_on_truck(truck_id)
            recalculate_trip_rates(truck_id)
    return {"ok": True}

@app.put("/api/requests/{rid}/drop-sequence")
async def update_drop_sequence(rid: int, request: Request):
    user = get_user(request)
    body = await request.json()
    new_seq = body.get("drop_sequence")
    if not new_seq or new_seq < 1: raise HTTPException(400, "drop_sequence required and must be >= 1")
    if LOCAL_MODE:
        req = next((r for r in _store["truck_requests"] if r["id"] == rid), None)
        if not req: raise HTTPException(404, "Request not found")
    else:
        req = db_1("SELECT assigned_truck_id, drop_sequence, status_id, trip_id FROM truck_requests WHERE id=%s", (rid,))
        if not req: raise HTTPException(404, "Request not found")
    scope_vid, _ = vendor_scope(request)
    if scope_vid is not None:
        own = req if LOCAL_MODE else db_1("SELECT vendor_id, assigned_truck_id FROM truck_requests WHERE id=%s", (rid,))
        if not own or not _owned_by_vendor(own, scope_vid): raise HTTPException(404, "Request not found")
    # Drop numbers run 1..n inside each trip, whether or not a truck is on it yet.
    base = trip_base(req.get("trip_id"))
    if req.get("status_id") not in (2, 3):
        raise HTTPException(400, "Drop # can only be rearranged for Allocated or In Transit requests")
    if not base: raise HTTPException(400, "Request not allocated to a trip")
    if req.get("status_id") == 3 and trip_drop_started(base):
        raise HTTPException(400, "Drop # can no longer be rearranged: the driver has already arrived at the first drop")
    rows = trip_group_rows(base)
    rows.sort(key=lambda r: (r.get("drop_sequence") or 0, r.get("id") or 0))
    if len(rows) > 1:
        others = [r for r in rows if r["id"] != rid]
        pos = max(1, min(int(new_seq), len(rows)))
        ordered = others[:pos - 1] + [r for r in rows if r["id"] == rid] + others[pos - 1:]
        apply_trip_order(base, ordered)
    truck_id = req.get("assigned_truck_id")
    if truck_id:
        freeze_trip_ids_on_truck(truck_id)
        recalculate_trip_rates(truck_id)
    return {"ok": True}

# ---------------------------------------------------------------------------
# Pending Allocations
# ---------------------------------------------------------------------------

def origin_city_key(city, port_id):
    """Pending Allocation groups requests by origin port city: ports with the same city (any
    case / spacing) are one group; a port with no city is a group of its own."""
    c = re.sub(r"\s+", " ", str(city or "")).strip().lower()
    return f"city:{c}" if c else f"port:{port_id}"

RATE_FIGURE_KEYS = ("rate_per_trip", "default_rate", "estimated_cost", "actual_cost")

def _strip_rate_figures(obj):
    """Pending Allocation never shows rate figures: drop them from the response
    (trucks are still listed cheapest first)."""
    if isinstance(obj, list):
        return [_strip_rate_figures(x) for x in obj]
    if isinstance(obj, dict):
        return {k: _strip_rate_figures(v) for k, v in obj.items() if k not in RATE_FIGURE_KEYS}
    return obj

@app.get("/api/pending-allocations")
def list_pending(request: Request):
    if LOCAL_MODE:
        for r in _store["truck_requests"]:
            if r.get("status_id") == 1 and not any(pa.get("truck_request_id") == r["id"] and pa.get("is_accepted") is None for pa in _store["pending_allocations"]):
                _store["pending_allocations"].append({"id": nid("pending_allocations"), "truck_request_id": r["id"], "suggested_truck_id": None, "suggestion_reason": "Reverted to pending", "is_accepted": None, "allocated_by": None, "allocated_at": None, "created_at": nows()})
        result = []
        for pa in _store["pending_allocations"]:
            if pa.get("is_accepted") is not None: continue
            req = next((r for r in _store["truck_requests"] if r["id"] == pa["truck_request_id"]), None)
            if not req: continue
            if req.get("status_id") != 1: continue
            item = {**row2d(pa)}
            item.update({"request_number": req.get("request_number", ""), "requestor_name": req.get("requestor_name", ""),
                "pickup_datetime": req.get("pickup_datetime", ""), "call_datetime": req.get("call_datetime", ""),
                "international_mawb": req.get("international_mawb", "") or "",
                "domestic_mawb": req.get("domestic_mawb", "") or "",
                "origin_port_id": req.get("origin_port_id"),
                "destination_port_id": req.get("destination_port_id"), "truck_type_id": req.get("truck_type_id"),
                "account_id": req.get("account_id"), "department_id": req.get("department_id"),
                "packaging_type_id": req.get("packaging_type_id"), "quantity": req.get("quantity", 0),
                "weight_kg": req.get("weight_kg", 0), "volume_cbm": req.get("volume_cbm", 0),
                "origin_port_name": next((p["name"] for p in _store["ports"] if p["id"] == req.get("origin_port_id")), ""),
                "origin_lat": next((p.get("latitude") for p in _store["ports"] if p["id"] == req.get("origin_port_id")), None),
                "origin_lon": next((p.get("longitude") for p in _store["ports"] if p["id"] == req.get("origin_port_id")), None),
                "destination_port_name": next((p["name"] for p in _store["ports"] if p["id"] == req.get("destination_port_id")), ""),
                "dest_lat": next((p.get("latitude") for p in _store["ports"] if p["id"] == req.get("destination_port_id")), None),
                "dest_lon": next((p.get("longitude") for p in _store["ports"] if p["id"] == req.get("destination_port_id")), None),
                "department_name": next((d["name"] for d in _store["departments"] if d["id"] == req.get("department_id")), ""),
                "account_name": next((a["name"] for a in _store["accounts"] if a["id"] == req.get("account_id")), ""),
                "packaging_type_name": next((p["name"] for p in _store["packaging_types"] if p["id"] == req.get("packaging_type_id")), ""),
                "truck_type_name": next((t["name"] for t in _store["truck_types"] if t["id"] == req.get("truck_type_id")), ""),
                "max_capacity_kg": next((t.get("max_capacity_kg", 0) for t in _store["truck_types"] if t["id"] == req.get("truck_type_id")), 0),
                "max_capacity_cbm": next((t.get("max_capacity_cbm", 0) for t in _store["truck_types"] if t["id"] == req.get("truck_type_id")), 0)})
            _pcity = {p["id"]: p.get("city") for p in _store["ports"]}
            item["origin_city"] = _pcity.get(req.get("origin_port_id")) or ""
            _ck = origin_city_key(_pcity.get(req.get("origin_port_id")), req.get("origin_port_id"))
            same = [r for r in _store["truck_requests"] if r["id"] != req["id"] and r.get("status_id") == 1
                    and origin_city_key(_pcity.get(r.get("origin_port_id")), r.get("origin_port_id")) == _ck]
            sug = []
            for sr in same:
                try:
                    if not req.get("call_datetime") or not sr.get("call_datetime"): continue
                    dt1 = datetime.fromisoformat(str(req.get("call_datetime")).replace(" ", "T").replace("Z", "+00:00"))
                    dt2 = datetime.fromisoformat(str(sr.get("call_datetime")).replace(" ", "T").replace("Z", "+00:00"))
                    if abs((dt1 - dt2).total_seconds()) <= 14400:
                        sug.append({"request_id": sr["id"], "request_number": sr.get("request_number", ""), "requestor_name": sr.get("requestor_name", ""), "call_datetime": str(sr.get("call_datetime", "")),
                            "packaging_type_name": next((p["name"] for p in _store["packaging_types"] if p["id"] == sr.get("packaging_type_id")), ""),
                            "quantity": sr.get("quantity", 0), "weight_kg": sr.get("weight_kg", 0), "volume_cbm": sr.get("volume_cbm", 0),
                            "reason": ("Same origin" if sr.get("origin_port_id") == req.get("origin_port_id") else "Same origin city") + ", similar initial call time"})
                except: pass
            item["consolidation_suggestions"] = sug
            avail = [t for t in _store["trucks"] if t.get("status") in ("available", "assigned") and t.get("is_available", True)]
            in_transit_truck_ids = set(r.get("assigned_truck_id") for r in _store["truck_requests"] if r.get("status_id") == 3 and r.get("assigned_truck_id"))
            avail = [t for t in avail if t["id"] not in in_transit_truck_ids]
            truck_list = []
            for t in avail:
                cur_reqs = [r for r in _store["truck_requests"] if r.get("assigned_truck_id") == t["id"] and r.get("status_id") not in (4, 5, 7)]
                truck_origins = list(set(r.get("origin_port_id") for r in cur_reqs if r.get("origin_port_id")))
                ttcaps = [c for c in _store["truck_type_capacities"] if c["truck_type_id"] == t.get("truck_type_id")]
                pkg_counts = {}
                for r in cur_reqs:
                    pid = r.get("packaging_type_id")
                    pkg_counts[pid] = pkg_counts.get(pid, 0) + r.get("quantity", 0)
                majority_pkg = max(pkg_counts, key=pkg_counts.get) if pkg_counts else req.get("packaging_type_id")
                cur_qty = pkg_counts.get(majority_pkg, 0)
                cap = next((c["max_quantity"] for c in ttcaps if c["packaging_type_id"] == majority_pkg), 0)
                remaining = (cap - cur_qty) if cap > 0 else 999
                vendor_name = next((v["name"] for v in _store["vendors"] if v["id"] == t.get("vendor_id")), "")
                rate_match = next((r for r in _store["vendor_rates"]
                    if r.get("vendor_id") == t.get("vendor_id") and r.get("truck_type_id") == t.get("truck_type_id")
                    and r.get("origin_port_id") == req.get("origin_port_id")
                    and r.get("is_active", True)), None)
                rate_per_trip = rate_match.get("rate_per_trip", 0) if rate_match else 0
                default_rate = rate_match.get("default_rate", 0) if rate_match else 0
                truck_list.append({"id": t["id"], "plate_number": t["plate_number"],
                    "vendor_name": vendor_name,
                    "vendor_id": t.get("vendor_id"),
                    "truck_type_id": t.get("truck_type_id"),
                    "truck_type_name": next((tt["name"] for tt in _store["truck_types"] if tt["id"] == t.get("truck_type_id")), ""),
                    "status": t.get("status"),
                    "current_qty": cur_qty, "max_qty": cap, "remaining_qty": remaining,
                    "assigned_origins": truck_origins,
                    "rate_per_trip": rate_per_trip, "default_rate": default_rate,
                    "driver_name": t.get("driver_name", ""), "driver_phone": t.get("driver_phone", ""),
                    "majority_pkg_name": next((p["name"] for p in _store["packaging_types"] if p["id"] == majority_pkg), ""),
                    "pkg_capacities": {str(c["packaging_type_id"]): {"max": c["max_quantity"], "current": pkg_counts.get(c["packaging_type_id"], 0)} for c in ttcaps},
                    "current_drops": [{"request_id": r["id"], "request_number": r.get("request_number",""), "drop_sequence": r.get("drop_sequence"), "destination_port_name": next((p["name"] for p in _store["ports"] if p["id"] == r.get("destination_port_id")), "")} for r in cur_reqs if r.get("drop_sequence")]})
            truck_list.sort(key=lambda x: x["rate_per_trip"] if x["rate_per_trip"] > 0 else 999999)
            item["available_trucks"] = truck_list
            result.append(item)
        return _strip_rate_figures(result)
    db_x("""INSERT INTO pending_allocations (truck_request_id, suggestion_reason)
        SELECT tr.id, 'Reverted to pending' FROM truck_requests tr
        WHERE tr.status_id=1 AND NOT EXISTS (
            SELECT 1 FROM pending_allocations pa WHERE pa.truck_request_id=tr.id AND pa.is_accepted IS NULL)""")
    rows = db_q("""SELECT pa.*, tr.request_number, tr.requestor_name, tr.pickup_datetime, tr.call_datetime,
        tr.international_mawb, tr.domestic_mawb,
        tr.origin_port_id, tr.destination_port_id, tr.truck_type_id, tr.account_id, tr.department_id,
        tr.packaging_type_id, tr.quantity, tr.weight_kg, tr.volume_cbm,
        po.name as origin_port_name, po.latitude as origin_lat, po.longitude as origin_lon, po.city as origin_city,
        pd.name as destination_port_name, pd.latitude as dest_lat, pd.longitude as dest_lon,
        d.name as department_name, ac.name as account_name,
        pt.name as packaging_type_name, tt.name as truck_type_name,
        tt.max_capacity_kg, tt.max_capacity_cbm
        FROM pending_allocations pa JOIN truck_requests tr ON pa.truck_request_id=tr.id
        LEFT JOIN ports po ON tr.origin_port_id=po.id LEFT JOIN ports pd ON tr.destination_port_id=pd.id
        LEFT JOIN departments d ON tr.department_id=d.id
        LEFT JOIN accounts ac ON tr.account_id=ac.id
        LEFT JOIN packaging_types pt ON tr.packaging_type_id=pt.id
        LEFT JOIN truck_types tt ON tr.truck_type_id=tt.id
        WHERE pa.is_accepted IS NULL AND tr.status_id=1 ORDER BY pa.created_at DESC""")
    # Everything below is loaded in a few bulk queries and assembled in memory: the old
    # per-request / per-truck queries (thousands, each on a new connection) took longer
    # than the 30-second proxy limit once production had a realistic number of trucks.
    pkg_names = {p["id"]: p["name"] for p in db_q("SELECT id, name FROM packaging_types")}
    open_pending = db_q("""SELECT tr.id, tr.request_number, tr.requestor_name, tr.call_datetime, tr.quantity, tr.weight_kg,
        tr.volume_cbm, tr.packaging_type_id, tr.origin_port_id, po.city as origin_city
        FROM truck_requests tr LEFT JOIN ports po ON po.id=tr.origin_port_id
        WHERE tr.status_id=1 AND tr.call_datetime IS NOT NULL""")
    trucks = db_q("""SELECT t.id,t.plate_number,t.truck_type_id,t.vendor_id,t.status,v.name as vendor_name,tt.name as truck_type_name,t.driver_name,t.driver_phone
        FROM trucks t LEFT JOIN vendors v ON t.vendor_id=v.id LEFT JOIN truck_types tt ON t.truck_type_id=tt.id
        WHERE t.status IN ('available','assigned') AND t.is_active=1 AND t.is_available=1
        AND t.id NOT IN (SELECT assigned_truck_id FROM truck_requests WHERE status_id=3 AND assigned_truck_id IS NOT NULL)""")
    caps_by_tt = {}
    for c in db_q("SELECT truck_type_id, packaging_type_id, max_quantity FROM truck_type_capacities"):
        caps_by_tt.setdefault(c["truck_type_id"], []).append({"packaging_type_id": c["packaging_type_id"], "max_quantity": c["max_quantity"]})
    pkg_by_truck, origins_by_truck, drops_by_truck = {}, {}, {}
    for r in db_q("""SELECT assigned_truck_id, packaging_type_id, SUM(quantity) as total FROM truck_requests
            WHERE assigned_truck_id IS NOT NULL AND status_id NOT IN (4,5,7) GROUP BY assigned_truck_id, packaging_type_id"""):
        pkg_by_truck.setdefault(r["assigned_truck_id"], {})[r["packaging_type_id"]] = r["total"]
    for r in db_q("""SELECT DISTINCT assigned_truck_id, origin_port_id FROM truck_requests
            WHERE assigned_truck_id IS NOT NULL AND status_id NOT IN (4,5,7)"""):
        if r.get("origin_port_id"):
            origins_by_truck.setdefault(r["assigned_truck_id"], []).append(r["origin_port_id"])
    for r in db_q("""SELECT tr.assigned_truck_id, tr.id as request_id, tr.request_number, tr.drop_sequence, pd.name as destination_port_name
            FROM truck_requests tr LEFT JOIN ports pd ON tr.destination_port_id=pd.id
            WHERE tr.assigned_truck_id IS NOT NULL AND tr.status_id NOT IN (4,5,7) AND tr.drop_sequence IS NOT NULL
            ORDER BY tr.drop_sequence"""):
        tid = r.pop("assigned_truck_id")
        drops_by_truck.setdefault(tid, []).append(r)
    rates = {}
    for r in db_q("""SELECT vendor_id, truck_type_id, origin_port_id, rate_per_trip, default_rate FROM vendor_rates
            WHERE is_active=1 ORDER BY id"""):
        rates.setdefault((r["vendor_id"], r["truck_type_id"], r["origin_port_id"]), r)   # first match, like LIMIT 1

    def _dt(v):
        if v is None or v == "":
            return None
        if isinstance(v, datetime):
            return v
        try:
            return datetime.strptime(str(v).replace("T", " ")[:19], "%Y-%m-%d %H:%M:%S")
        except ValueError:
            try:
                return datetime.strptime(str(v).replace("T", " ")[:16], "%Y-%m-%d %H:%M")
            except ValueError:
                return None

    for item in rows:
        ref = _dt(item.get("call_datetime"))
        same = []
        if ref is not None:
            for o in open_pending:
                od = _dt(o.get("call_datetime"))
                # Same rule as before: TIMESTAMPDIFF(HOUR) counts whole hours, so within 4 h means < 5 h apart.
                if (o["id"] != item["truck_request_id"]
                        and origin_city_key(o.get("origin_city"), o.get("origin_port_id")) == origin_city_key(item.get("origin_city"), item["origin_port_id"])
                        and od is not None and int(abs((od - ref).total_seconds()) // 3600) <= 4):
                    same.append(o)
        item["consolidation_suggestions"] = [{"request_id": s["id"], "request_number": s["request_number"], "requestor_name": s["requestor_name"], "call_datetime": str(s["call_datetime"]), "packaging_type_name": pkg_names.get(s["packaging_type_id"], ""), "quantity": s.get("quantity", 0), "weight_kg": s.get("weight_kg", 0), "volume_cbm": s.get("volume_cbm", 0), "reason": ("Same origin" if s.get("origin_port_id") == item["origin_port_id"] else "Same origin city") + ", similar initial call time"} for s in same]
        avail_trucks = []
        for t in trucks:
            at = {k: t[k] for k in ("id", "plate_number", "truck_type_id", "status", "vendor_name", "truck_type_name", "driver_name", "driver_phone")}
            at_ttcaps = caps_by_tt.get(t["truck_type_id"], [])
            pkg_counts = pkg_by_truck.get(t["id"], {})
            majority_pkg = max(pkg_counts, key=pkg_counts.get) if pkg_counts else item.get("packaging_type_id")
            cur_qty = pkg_counts.get(majority_pkg, 0)
            cap = next((c["max_quantity"] for c in at_ttcaps if c["packaging_type_id"] == majority_pkg), 0)
            at["current_qty"] = cur_qty
            at["max_qty"] = cap
            at["remaining_qty"] = (cap - cur_qty) if cap > 0 else 999
            at["majority_pkg_name"] = pkg_names.get(majority_pkg, "")
            at["pkg_capacities"] = {str(c["packaging_type_id"]): {"max": c["max_quantity"], "current": pkg_counts.get(c["packaging_type_id"], 0)} for c in at_ttcaps}
            at["assigned_origins"] = list(origins_by_truck.get(t["id"], []))
            rate_row = rates.get((t.get("vendor_id"), t["truck_type_id"], item["origin_port_id"]))
            at["rate_per_trip"] = rate_row.get("rate_per_trip", 0) if rate_row else 0
            at["default_rate"] = rate_row.get("default_rate", 0) if rate_row else 0
            at["current_drops"] = [dict(d) for d in drops_by_truck.get(t["id"], [])]
            avail_trucks.append(at)
        avail_trucks.sort(key=lambda x: x["rate_per_trip"] if x.get("rate_per_trip", 0) > 0 else 999999)
        item["available_trucks"] = avail_trucks
    return _strip_rate_figures(rows)

def _allocate_vendor(pid, user, body, vendor_id, consolidate_pa_ids):
    # Final Call is optional: without it the trip shows its Initial Call (TBC).
    final_call = str(body.get("final_call_datetime") or "").strip() or None
    if LOCAL_MODE:
        vendor = next((v for v in _store["vendors"] if v["id"] == vendor_id), None)
        if not vendor: raise HTTPException(400, "Vendor not found")
        pa = next((p for p in _store["pending_allocations"] if p["id"] == pid), None)
        if not pa or pa.get("is_accepted") is not None:
            raise HTTPException(404, "Not found")
        batch = [pa]
        for cpid in consolidate_pa_ids:
            cpa = next((p for p in _store["pending_allocations"] if p["id"] == cpid and p.get("is_accepted") is None), None)
            if cpa: batch.append(cpa)
        seen = set()
        batch = [p for p in batch if not (p["id"] in seen or seen.add(p["id"]))]
        reqs = []
        for p in batch:
            r = next((x for x in _store["truck_requests"] if x["id"] == p["truck_request_id"]), None)
            if not r or r.get("status_id") != 1:
                raise HTTPException(400, "Only pending requests can be allocated")
            reqs.append((p, r))
        consol_seqs = body.get("consolidate_drop_sequences", {}) or {}
        base = f"{trip_prefix_for_vendor(vendor_id)}-{next_seq_string('trip', width0=5)}"
        explicit, used = [], set()
        for i, (p, r) in enumerate(reqs):
            s = body.get("drop_sequence") if i == 0 else (consol_seqs.get(str(p["id"])) or consol_seqs.get(p["id"]))
            explicit.append(int(s) if s else None)
            if s: used.add(int(s))
        nxt = 1
        for i in range(len(explicit)):
            if explicit[i] is None:
                while nxt in used: nxt += 1
                explicit[i] = nxt
                used.add(nxt)
        email = user.get("email", "")
        tt_override = int(body["truck_type_id"]) if body.get("truck_type_id") else None
        _first = min(range(len(reqs)), key=lambda k: explicit[k]) if reqs else None
        batch_primary = reqs[_first][1].get("destination_port_id") if _first is not None else None
        for i, (p, r) in enumerate(reqs):
            seq = explicit[i]
            # A new trip starts clean: no driver / scan links / times left from an earlier trip.
            _clear_trip_exec([row2d(r)], user.get("email", "") or None)
            if tt_override: r["truck_type_id"] = tt_override
            r["vendor_id"] = vendor_id
            r["final_call_datetime"] = final_call
            _log_status(r["id"], r.get("status_id"), 2, "Pending Allocation: allocated to vendor", email)
            r["status_id"] = 2
            r["drop_sequence"] = seq
            r["trip_id"] = f"{base}-{_trip_letter(seq)}"
            r["estimated_cost"] = price_request(r, vendor_id, r.get("truck_type_id"), batch_primary)[1]
            r["updated_by"] = email
            r["updated_at"] = nows()
            p["suggested_truck_id"] = None
            p["is_accepted"] = True
            p["allocated_by"] = email
            p["allocated_at"] = nows()
        reletter_trip(base)   # same destination back to back -> one letter
        reprice_trip(base)    # one trip, one card: Rate/Trip once, extra ports at the Additional drop rate
        return {"ok": True, "trip_id": base}
    vendor = db_1("SELECT id FROM vendors WHERE id=%s AND is_active=1", (vendor_id,))
    if not vendor: raise HTTPException(400, "Vendor not found")
    pa = db_1("""SELECT pa.id, pa.truck_request_id, tr.status_id, tr.origin_port_id, tr.destination_port_id,
        tr.truck_type_id, tr.booking_date
        FROM pending_allocations pa JOIN truck_requests tr ON pa.truck_request_id=tr.id
        WHERE pa.id=%s AND pa.is_accepted IS NULL AND tr.status_id=1""", (pid,))
    if not pa: raise HTTPException(404, "Not found")
    batch = [pa]
    for cpid in consolidate_pa_ids:
        cpa = db_1("""SELECT pa.id, pa.truck_request_id, tr.status_id, tr.origin_port_id, tr.destination_port_id,
            tr.truck_type_id, tr.booking_date
            FROM pending_allocations pa JOIN truck_requests tr ON pa.truck_request_id=tr.id
            WHERE pa.id=%s AND pa.is_accepted IS NULL AND tr.status_id=1""", (cpid,))
        if cpa: batch.append(cpa)
    seen = set()
    batch = [p for p in batch if not (p["id"] in seen or seen.add(p["id"]))]
    base = f"{trip_prefix_for_vendor(vendor_id)}-{next_seq_string('trip', width0=5)}"
    consol_seqs = body.get("consolidate_drop_sequences", {}) or {}
    explicit, used = [], set()
    for i, p in enumerate(batch):
        s = body.get("drop_sequence") if i == 0 else (consol_seqs.get(str(p["id"])) or consol_seqs.get(p["id"]))
        explicit.append(int(s) if s else None)
        if s: used.add(int(s))
    nxt = 1
    for i in range(len(explicit)):
        if explicit[i] is None:
            while nxt in used: nxt += 1
            explicit[i] = nxt
            used.add(nxt)
    email = user.get("email", "")
    tt_override = int(body["truck_type_id"]) if body.get("truck_type_id") else None
    _first = min(range(len(batch)), key=lambda k: explicit[k]) if batch else None
    batch_primary = batch[_first].get("destination_port_id") if _first is not None else None
    for i, p in enumerate(batch):
        seq = explicit[i]
        # A new trip starts clean: no driver / scan links / times left from an earlier trip.
        _clear_trip_exec([db_1("SELECT * FROM truck_requests WHERE id=%s", (p["truck_request_id"],))], email or None)
        eff_tt = tt_override if tt_override else p.get("truck_type_id")
        est = price_request(p, vendor_id, eff_tt, batch_primary, drop_seq=seq)[1]
        db_x("""UPDATE truck_requests SET vendor_id=%s, final_call_datetime=%s, status_id=2,
            truck_type_id=%s, drop_sequence=%s, trip_id=%s, estimated_cost=%s, updated_by=%s, updated_at=NOW()
            WHERE id=%s""", (vendor_id, final_call, eff_tt, seq, f"{base}-{_trip_letter(seq)}", est, email, p["truck_request_id"]))
        _log_status(p["truck_request_id"], p.get("status_id") or 1, 2, "Pending Allocation: allocated to vendor", email)
        db_x("UPDATE pending_allocations SET suggested_truck_id=NULL, is_accepted=1, allocated_by=%s, allocated_at=NOW() WHERE id=%s", (email, p["id"]))
    reletter_trip(base)   # same destination back to back -> one letter
    reprice_trip(base)    # one trip, one card: Rate/Trip once, extra ports at the Additional drop rate
    return {"ok": True, "trip_id": base}

@app.post("/api/pending-allocations/vendor-suggestion")
async def vendor_suggestion(request: Request):
    """Lowest-rate vendor for the requests being put on one trip.

    Body: {"pending_ids": [...in drop order, drop 1 first...], "truck_type_id": n}.
    Each vendor's trip is priced from Rate Management with the same rules as the costs
    (drop 1 = main destination, later drops = Additional Destination Drop / Default Rate);
    the cheapest vendor is suggested. Only vendor names come back - never rate figures."""
    get_user(request)
    body = await request.json()
    try:
        pids = [int(x) for x in (body.get("pending_ids") or [])]
        tt_id = int(body.get("truck_type_id")) if body.get("truck_type_id") else None
    except (TypeError, ValueError):
        raise HTTPException(400, "Invalid selection")
    if not pids:
        raise HTTPException(400, "Select at least one request")
    if LOCAL_MODE:
        pas = {p["id"]: p for p in _store["pending_allocations"]}
        reqs = []
        for pid in pids:
            pa = pas.get(pid)
            r = next((x for x in _store["truck_requests"] if pa and x["id"] == pa.get("truck_request_id")), None)
            if not r: raise HTTPException(404, "Pending request not found")
            reqs.append(r)
        all_v = [v for v in _store["vendors"] if v.get("is_active", True)]
        port = lambda pid: next((p["name"] for p in _store["ports"] if p["id"] == pid), "")
        ttn = next((t["name"] for t in _store["truck_types"] if t["id"] == tt_id), "")
    else:
        reqs = []
        for pid in pids:
            r = db_1("""SELECT tr.id, tr.origin_port_id, tr.destination_port_id, tr.booking_date, tr.call_datetime,
                tr.final_call_datetime FROM pending_allocations pa
                JOIN truck_requests tr ON tr.id=pa.truck_request_id WHERE pa.id=%s""", (pid,))
            if not r: raise HTTPException(404, "Pending request not found")
            reqs.append(r)
        all_v = db_q("SELECT id, name FROM vendors WHERE is_active=1 ORDER BY name")
        pn = {p["id"]: p["name"] for p in db_q("SELECT id, name FROM ports")}
        port = lambda pid: pn.get(pid, "")
        ttn = (db_1("SELECT name FROM truck_types WHERE id=%s", (tt_id,)) or {}).get("name", "") if tt_id else ""
    main_dest = reqs[0].get("destination_port_id")
    # Rate cards are by city: show the cities the rates are looked up for.
    out = {"truck_type_name": ttn, "main_destination_name": port_city(main_dest) or port(main_dest),
           "origin_name": port_city(reqs[0].get("origin_port_id")) or port(reqs[0].get("origin_port_id")),
           "destination_ports": len(dict.fromkeys(r.get("destination_port_id") for r in reqs if r.get("destination_port_id"))),
           "suggested": [], "others": [], "no_rate": []}
    if not tt_id:
        out["message"] = "Select a truck type to see the lowest-rate vendor"
        return out
    priced = []
    # One card per trip: Rate/Trip + Additional drop rate x each further destination port,
    # on the date the trip will be priced (Final Call, else Initial Call - see trip_price_date).
    ref_date = trip_price_date(reqs[0], reqs)
    ccache = {}
    for v in all_v:
        card, total = trip_quote(v["id"], tt_id, [r.get("destination_port_id") for r in reqs],
                                 reqs[0].get("origin_port_id"), ref_date, ccache)
        ok = bool(card)
        if ok:
            priced.append((round(total, 2), v.get("name") or "", v["id"]))
        else:
            out["no_rate"].append({"vendor_id": v["id"], "vendor_name": v.get("name") or ""})
    priced.sort()
    if priced:
        best = priced[0][0]
        out["suggested"] = [{"vendor_id": vid, "vendor_name": n} for t, n, vid in priced if t == best]
        out["others"] = [{"vendor_id": vid, "vendor_name": n} for t, n, vid in priced if t != best]
    else:
        out["message"] = "No vendor has a rate in Rate Card Management for this route (origin city / destination city) and truck type"
    return out

def _check_same_origin_city(pa_ids):
    """Requests put on one trip must share an origin port city (several origin ports of the
    same city become pickup stops of the trip)."""
    keys = set()
    for p in pa_ids:
        try:
            p = int(p)
        except (TypeError, ValueError):
            continue
        if LOCAL_MODE:
            pa = next((x for x in _store["pending_allocations"] if x["id"] == p), None)
            r = next((x for x in _store["truck_requests"] if pa and x["id"] == pa.get("truck_request_id")), None)
            if not r:
                continue
            port = next((x for x in _store["ports"] if x["id"] == r.get("origin_port_id")), {}) or {}
            keys.add(origin_city_key(port.get("city"), r.get("origin_port_id")))
        else:
            r = db_1("""SELECT tr.origin_port_id, po.city FROM pending_allocations pa JOIN truck_requests tr
                ON tr.id=pa.truck_request_id LEFT JOIN ports po ON po.id=tr.origin_port_id WHERE pa.id=%s""", (p,))
            if r:
                keys.add(origin_city_key(r.get("city"), r.get("origin_port_id")))
    if len(keys) > 1:
        raise HTTPException(400, "Only requests whose origin ports are in the same city can be put on one trip")

@app.post("/api/pending-allocations/{pid}/allocate")
async def allocate(pid: int, request: Request):
    user = get_user(request)
    body = await request.json()
    truck_id = body.get("truck_id")
    vendor_id = body.get("vendor_id")
    consolidate_pa_ids = body.get("consolidate_request_ids", [])
    if vendor_id:
        _check_same_origin_city([pid] + list(consolidate_pa_ids or []))
        return _allocate_vendor(pid, user, body, int(vendor_id), consolidate_pa_ids)
    if not truck_id: raise HTTPException(400, "truck_id or vendor_id required")
    final_call = body.get("final_call_datetime")
    if LOCAL_MODE:
        truck = next((t for t in _store["trucks"] if t["id"] == truck_id), None)
        if not truck: raise HTTPException(400, "Truck not found")
        for pa in _store["pending_allocations"]:
            if pa["id"] == pid:
                pa["suggested_truck_id"] = truck_id; pa["is_accepted"] = True; pa["allocated_by"] = user["email"]; pa["allocated_at"] = nows()
                for t in _store["trucks"]:
                    if t["id"] == truck_id: t["status"] = "assigned"; break
                for r in _store["truck_requests"]:
                    if r["id"] == pa["truck_request_id"]:
                        r["assigned_truck_id"] = truck_id; r["status_id"] = 2; r["updated_by"] = user["email"]; r["updated_at"] = nows(); r["truck_type_id"] = truck.get("truck_type_id")
                        r["vendor_id"] = truck.get("vendor_id")
                        if final_call is not None: r["final_call_datetime"] = final_call
                        req_drop_seq = body.get("drop_sequence")
                        if not req_drop_seq:
                            existing_seqs = [x.get("drop_sequence") for x in _store["truck_requests"] if x.get("assigned_truck_id") == truck_id and x.get("drop_sequence") is not None and x.get("status_id") in (2, 3) and x["id"] != r["id"]]
                            req_drop_seq = (max(existing_seqs) + 1) if existing_seqs else 1
                        if req_drop_seq:
                            existing_seqs = [x.get("drop_sequence") for x in _store["truck_requests"] if x.get("assigned_truck_id") == truck_id and x.get("drop_sequence") is not None and x.get("status_id") in (2, 3) and x["id"] != r["id"]]
                            if req_drop_seq in existing_seqs:
                                for x in _store["truck_requests"]:
                                    if x.get("assigned_truck_id") == truck_id and x.get("drop_sequence") is not None and x.get("status_id") in (2, 3) and x["drop_sequence"] >= req_drop_seq and x["id"] != r["id"]:
                                        x["drop_sequence"] += 1
                            r["drop_sequence"] = req_drop_seq
                        rate_match = find_best_rate(truck.get("vendor_id"), truck.get("truck_type_id"), r.get("origin_port_id"), r.get("destination_port_id"), booking_date=r.get("booking_date"))
                        if rate_match: r["estimated_cost"] = compute_rate(rate_match, r.get("destination_port_id"), r.get("drop_sequence"))
                        primary_dest_id = r.get("destination_port_id")
                        break
                for cpid in consolidate_pa_ids:
                    cpa = next((p for p in _store["pending_allocations"] if p["id"] == cpid), None)
                    if not cpa: continue
                    crid = cpa["truck_request_id"]
                    for r2 in _store["truck_requests"]:
                        if r2["id"] == crid:
                            r2["assigned_truck_id"] = truck_id; r2["status_id"] = 2; r2["updated_by"] = user["email"]; r2["updated_at"] = nows(); r2["truck_type_id"] = truck.get("truck_type_id")
                            r2["vendor_id"] = truck.get("vendor_id")
                            if final_call is not None: r2["final_call_datetime"] = final_call
                            consol_seqs = body.get("consolidate_drop_sequences", {})
                            consol_drop_seq = consol_seqs.get(str(cpid)) or consol_seqs.get(cpid)
                            if consol_drop_seq:
                                existing_seqs = [x.get("drop_sequence") for x in _store["truck_requests"] if x.get("assigned_truck_id") == truck_id and x.get("drop_sequence") is not None and x.get("status_id") in (2, 3) and x["id"] != r2["id"]]
                                if consol_drop_seq in existing_seqs:
                                    for x in _store["truck_requests"]:
                                        if x.get("assigned_truck_id") == truck_id and x.get("drop_sequence") is not None and x.get("status_id") in (2, 3) and x["drop_sequence"] >= consol_drop_seq and x["id"] != r2["id"]:
                                            x["drop_sequence"] += 1
                                r2["drop_sequence"] = consol_drop_seq
                            rate_match2, est2, _ = price_request(r2, truck.get("vendor_id"), truck.get("truck_type_id"), primary_dest_id)
                            if rate_match2: r2["estimated_cost"] = est2
                            break
                    cpa["suggested_truck_id"] = truck_id; cpa["is_accepted"] = True; cpa["allocated_by"] = user["email"]; cpa["allocated_at"] = nows()
                freeze_trip_ids_on_truck(truck_id)
                recalculate_trip_rates(truck_id)
                return {"ok": True}
        raise HTTPException(404, "Not found")
    pa = db_1("SELECT truck_request_id FROM pending_allocations WHERE id=%s", (pid,))
    if not pa: raise HTTPException(404, "Pending allocation not found")
    truck = db_1("SELECT vendor_id, truck_type_id FROM trucks WHERE id=%s", (truck_id,))
    if not truck: raise HTTPException(400, "Truck not found")
    db_x("UPDATE pending_allocations SET suggested_truck_id=%s,is_accepted=1,allocated_by=%s,allocated_at=NOW() WHERE id=%s", (truck_id, user["email"], pid))
    db_x("UPDATE trucks SET status='assigned' WHERE id=%s", (truck_id,))
    if pa:
        tr = db_1("SELECT origin_port_id, destination_port_id, truck_type_id, booking_date FROM truck_requests WHERE id=%s", (pa["truck_request_id"],))
        rate = None
        if tr and truck:
            rate = price_request(tr, truck["vendor_id"], truck["truck_type_id"])[0]
        primary_dest_id = tr.get("destination_port_id") if tr else None
        req_drop_seq = body.get("drop_sequence")
        if not req_drop_seq:
            max_seq = db_1("SELECT MAX(drop_sequence) as max_seq FROM truck_requests WHERE assigned_truck_id=%s AND drop_sequence IS NOT NULL AND status_id IN (2,3)", (truck_id,))
            req_drop_seq = (max_seq["max_seq"] + 1) if max_seq and max_seq.get("max_seq") else 1
        est = price_request(tr, truck["vendor_id"], truck["truck_type_id"], drop_seq=req_drop_seq or 1)[1] if rate and tr else 0
        drop_seq_sql = ""
        drop_seq_params = []
        if req_drop_seq:
            existing = db_1("SELECT drop_sequence FROM truck_requests WHERE assigned_truck_id=%s AND drop_sequence=%s AND status_id IN (2,3)", (truck_id, req_drop_seq))
            if existing:
                db_x("UPDATE truck_requests SET drop_sequence=drop_sequence+1 WHERE assigned_truck_id=%s AND drop_sequence>=%s AND status_id IN (2,3)", (truck_id, req_drop_seq))
            drop_seq_sql = ", drop_sequence=%s"
            drop_seq_params = [req_drop_seq]
        db_x(f"UPDATE truck_requests SET assigned_truck_id=%s,status_id=2,updated_by=%s,estimated_cost=%s,truck_type_id=%s,vendor_id=%s,final_call_datetime=%s,updated_at=NOW(){drop_seq_sql} WHERE id=%s",
             (truck_id, user["email"], est, truck["truck_type_id"], truck.get("vendor_id"), final_call)+tuple(drop_seq_params)+(pa["truck_request_id"],))
    for cpid in consolidate_pa_ids:
        cpa = db_1("SELECT truck_request_id FROM pending_allocations WHERE id=%s", (cpid,))
        if not cpa: continue
        crid = cpa["truck_request_id"]
        ctr = db_1("SELECT origin_port_id, destination_port_id, truck_type_id, booking_date FROM truck_requests WHERE id=%s", (crid,))
        rate2, est2_p = None, 0
        if ctr and truck:
            rate2, est2_p, _ = price_request(ctr, truck["vendor_id"], truck["truck_type_id"], primary_dest_id,
                                             drop_seq=(body.get("consolidate_drop_sequences", {}) or {}).get(str(cpid)) or (body.get("consolidate_drop_sequences", {}) or {}).get(cpid) or 2)
        consol_seqs = body.get("consolidate_drop_sequences", {})
        consol_drop_seq = consol_seqs.get(str(cpid)) or consol_seqs.get(cpid)
        est2 = est2_p if rate2 and ctr else 0
        c_drop_seq_sql = ""
        c_drop_seq_params = []
        if consol_drop_seq:
            c_existing = db_1("SELECT drop_sequence FROM truck_requests WHERE assigned_truck_id=%s AND drop_sequence=%s AND status_id IN (2,3)", (truck_id, consol_drop_seq))
            if c_existing:
                db_x("UPDATE truck_requests SET drop_sequence=drop_sequence+1 WHERE assigned_truck_id=%s AND drop_sequence>=%s AND status_id IN (2,3)", (truck_id, consol_drop_seq))
            c_drop_seq_sql = ", drop_sequence=%s"
            c_drop_seq_params = [consol_drop_seq]
        db_x(f"UPDATE truck_requests SET assigned_truck_id=%s,status_id=2,updated_by=%s,estimated_cost=%s,truck_type_id=%s,vendor_id=%s,final_call_datetime=%s,updated_at=NOW(){c_drop_seq_sql} WHERE id=%s",
             (truck_id, user["email"], est2, truck["truck_type_id"], truck.get("vendor_id"), final_call)+tuple(c_drop_seq_params)+(crid,))
        db_x("UPDATE pending_allocations SET suggested_truck_id=%s,is_accepted=1,allocated_by=%s,allocated_at=NOW() WHERE id=%s", (truck_id, user["email"], cpid))
    freeze_trip_ids_on_truck(truck_id)
    recalculate_trip_rates(truck_id)
    return {"ok": True}

def _trip_payload(key, rs, truck, available_trucks, drivers=None, assigned_driver=None):
    first = rs[0]
    status = 3 if any(x.get("status_id") == 3 for x in rs) else 2
    trucks = available_trucks
    want_tt = first.get("truck_type_id")
    if trucks is not None and want_tt is not None:
        trucks = [t for t in trucks if t.get("truck_type_id") == want_tt]
    if drivers is not None and want_tt is not None:
        # Only accounts whose truck is the trip's truck type can take the trip.
        drivers = [d for d in drivers if d.get("truck_type_id") == want_tt]
    units, cap, pct = _trip_util(rs)
    planned = None
    if first.get("planned_driver_account_id"):
        planned = _driver_public(_driver_row(first.get("planned_driver_account_id")))
    return {
        "trip_id": key,
        "status_id": status,
        "vendor_id": first.get("vendor_id"),
        "vendor_name": first.get("vendor_name") or "",
        "truck_type_id": first.get("truck_type_id"),
        "truck_type_name": first.get("truck_type_name"),
        "origin_port_id": first.get("origin_port_id"),
        # Several pickup stops (origin ports of one city): all of them, in drop order.
        "origin_port_name": " / ".join(dict.fromkeys(x.get("origin_port_name") for x in rs if x.get("origin_port_name")))
                            or first.get("origin_port_name"),
        "origin_port_ids": list(dict.fromkeys(x.get("origin_port_id") for x in rs if x.get("origin_port_id"))),
        "destination_port_name": first.get("destination_port_name"),
        "final_call_datetime": first.get("final_call_datetime"),
        # No Final Call yet (it is optional at allocation): show the earliest Initial Call (TBC).
        "call_datetime": min((x.get("call_datetime") for x in rs if x.get("call_datetime")), key=str, default=None),
        # ...and the latest one, so the page can show the range across the drops.
        "call_datetime_max": max((x.get("call_datetime") for x in rs if x.get("call_datetime")), key=str, default=None),
        "department_ids": sorted({x.get("department_id") for x in rs if x.get("department_id")}),
        "assigned_truck": truck,
        "assigned_driver": assigned_driver,
        # Driver picked before the Final Call (not on the driver app yet).
        "planned_driver": planned,
        # Truck utilisation: the trip's quantity in base units / the truck type's capacity.
        "units": units,
        "max_capacity_units": cap,
        "utilisation": pct,
        "requests": rs,
        "available_trucks": trucks,
        "drivers": drivers,
    }

def _tt_capacity(tt_id):
    if not tt_id:
        return None
    if LOCAL_MODE:
        tt = next((t for t in _store["truck_types"] if t["id"] == tt_id), None)
        return tt.get("max_capacity_units") if tt else None
    row = db_1("SELECT max_capacity_units FROM truck_types WHERE id=%s", (tt_id,))
    return row.get("max_capacity_units") if row else None

def _trip_util(rs, tt_id=None, cfg=None):
    """(base units, capacity, utilisation %) of a trip's requests on a truck type (default:
    the trip's own) - the same figure as the Trip Utilisation box on Pending Allocation."""
    if cfg is None:
        cfg = load_capacity_conversion()
    units = round(sum(to_base_units(r.get("quantity"), r.get("packaging_type_id"), cfg) for r in rs), 3)
    if tt_id is None:
        tt_id = next((r.get("truck_type_id") for r in rs if r.get("truck_type_id")), None)
    cap = _tt_capacity(tt_id)
    return units, cap, utilisation_pct(units, cap)

@app.get("/api/trip-assignments")
def trip_assignments(request: Request):
    vid, _user = vendor_scope(request)
    if LOCAL_MODE:
        rows = [row2d(r) for r in _store["truck_requests"] if r.get("status_id") == 2 and not r.get("assigned_truck_id")]
        if vid is not None:
            rows = [r for r in rows if _owned_by_vendor(r, vid)]
        truck_ids = {r.get("assigned_truck_id") for r in rows if r.get("assigned_truck_id")}
        for tid in truck_ids:
            peers = [x for x in _store["truck_requests"] if x.get("assigned_truck_id") == tid]
            for r in peers:
                if r.get("status_id") in (2, 3) and not r.get("trip_id"):
                    resolve_trip_id(r, peers)
        store_trip = {x["id"]: x.get("trip_id") for x in _store["truck_requests"]}
        for r in rows:
            r["trip_id"] = r.get("trip_id") or store_trip.get(r["id"])
        avail_trucks = None
        if vid is not None:
            avail_trucks = []
            for t in _store["trucks"]:
                if t.get("vendor_id") != vid: continue
                if not t.get("is_available", True): continue
                if t.get("status") not in ("available", "assigned"): continue
                active = [r for r in _store["truck_requests"] if r.get("assigned_truck_id") == t["id"] and r.get("status_id") in (2, 3)]
                avail_trucks.append({"id": t["id"], "plate_number": t["plate_number"], "vendor_id": t.get("vendor_id"),
                    "truck_type_id": t.get("truck_type_id"),
                    "truck_type_name": next((tt["name"] for tt in _store["truck_types"] if tt["id"] == t.get("truck_type_id")), ""),
                    "driver_name": t.get("driver_name", ""), "driver_phone": t.get("driver_phone", ""),
                    "status": t.get("status"), "active_requests": len(active)})
            avail_trucks.sort(key=lambda x: x["plate_number"])
        drivers = None
        if vid is not None:
            drivers = [_driver_public(d) for d in _driver_rows(vid, active_only=True)]
        groups = {}
        for r in rows:
            key = trip_base(r.get("trip_id")) or f"req-{r['id']}"
            groups.setdefault(key, []).append(r)
        out = []
        for key, rs in groups.items():
            rs.sort(key=lambda x: (x.get("drop_sequence") is None, x.get("drop_sequence") or 0, x["id"]))
            first = rs[0]
            truck = None
            if first.get("assigned_truck_id"):
                t = next((x for x in _store["trucks"] if x["id"] == first["assigned_truck_id"]), None)
                if t:
                    truck = {"id": t["id"], "plate_number": t["plate_number"], "driver_name": t.get("driver_name", ""),
                             "driver_phone": t.get("driver_phone", ""), "status": t.get("status")}
            for r in rs:
                r["truck_type_name"] = r.get("truck_type_name") or next((tt["name"] for tt in _store["truck_types"] if tt["id"] == r.get("truck_type_id")), "")
                r["origin_port_name"] = r.get("origin_port_name") or next((p["name"] for p in _store["ports"] if p["id"] == r.get("origin_port_id")), "")
                r["destination_port_name"] = r.get("destination_port_name") or next((p["name"] for p in _store["ports"] if p["id"] == r.get("destination_port_id")), "")
                r["packaging_type_name"] = next((p["name"] for p in _store["packaging_types"] if p["id"] == r.get("packaging_type_id")), "")
                r["account_name"] = next((a["name"] for a in _store["accounts"] if a["id"] == r.get("account_id")), "")
                r["department_name"] = next((d["name"] for d in _store["departments"] if d["id"] == r.get("department_id")), "")
                tv = r.get("vendor_id")
                if not tv and r.get("assigned_truck_id"):
                    trow = next((x for x in _store["trucks"] if x["id"] == r.get("assigned_truck_id")), None)
                    tv = trow.get("vendor_id") if trow else None
                r["vendor_name"] = next((v["name"] for v in _store["vendors"] if v["id"] == tv), "")
                r["requestor_name"] = r.get("requestor_name", "")
            out.append(_trip_payload(key, rs, truck, avail_trucks, drivers,
                                     _driver_public(_driver_row(first.get("driver_account_id")))
                                     if first.get("driver_account_id") else None))
        out.sort(key=lambda x: str(x.get("final_call_datetime") or x.get("call_datetime") or "9999-12-31").replace("T", " "))
        return out
    rows = db_q("""SELECT tr.id, tr.request_number, tr.requestor_name, tr.status_id, tr.drop_sequence, tr.trip_id,
        tr.assigned_truck_id, tr.vendor_id, tr.final_call_datetime, tr.call_datetime, tr.quantity, tr.weight_kg, tr.volume_cbm,
        tr.packaging_type_id, tr.destination_port_id, tr.origin_port_id, tr.truck_type_id, tr.account_id,
        tr.department_id, tr.driver_account_id, tr.planned_driver_account_id, tr.international_mawb, tr.domestic_mawb, tr.fid,
        tt.name as truck_type_name, po.name as origin_port_name, pd.name as destination_port_name,
        pt.name as packaging_type_name, a.name as account_name, dp.name as department_name, COALESCE(vv.name, v.name) as vendor_name
        FROM truck_requests tr
        LEFT JOIN departments dp ON tr.department_id=dp.id
        LEFT JOIN truck_types tt ON tr.truck_type_id=tt.id
        LEFT JOIN ports po ON tr.origin_port_id=po.id
        LEFT JOIN ports pd ON tr.destination_port_id=pd.id
        LEFT JOIN packaging_types pt ON tr.packaging_type_id=pt.id
        LEFT JOIN accounts a ON tr.account_id=a.id
        LEFT JOIN vendors vv ON tr.vendor_id=vv.id
        LEFT JOIN trucks tk ON tr.assigned_truck_id=tk.id
        LEFT JOIN vendors v ON tk.vendor_id=v.id
        WHERE tr.status_id=2 AND tr.assigned_truck_id IS NULL ORDER BY tr.id""")
    trucks_by_id = {}
    if rows:
        tid_set = {r.get("assigned_truck_id") for r in rows if r.get("assigned_truck_id")}
        for tid in tid_set:
            trucks_by_id[tid] = db_1("SELECT id, plate_number, driver_name, driver_phone, vendor_id, status FROM trucks WHERE id=%s", (tid,))
    if vid is not None:
        rows = [r for r in rows if r.get("vendor_id") == vid
                or (r.get("assigned_truck_id") and (trucks_by_id.get(r["assigned_truck_id"]) or {}).get("vendor_id") == vid)]
    resolved = {}
    for tid in {r.get("assigned_truck_id") for r in rows if r.get("assigned_truck_id")}:
        peers = db_q("""SELECT id, request_number, status_id, drop_sequence, trip_id,
            assigned_truck_id, account_id FROM truck_requests WHERE assigned_truck_id=%s""", (tid,))
        for p in peers:
            if p.get("status_id") in (2, 3) and not p.get("trip_id"):
                resolve_trip_id(p, peers)
            if p.get("trip_id"):
                resolved[p["id"]] = p["trip_id"]
    for r in rows:
        r["trip_id"] = r.get("trip_id") or resolved.get(r["id"])
    avail_trucks = None
    if vid is not None:
        avail_trucks = db_q("""SELECT t.id, t.plate_number, t.vendor_id, t.driver_name, t.driver_phone, t.status, t.truck_type_id,
            tt.name as truck_type_name FROM trucks t LEFT JOIN truck_types tt ON t.truck_type_id=tt.id
            WHERE t.is_active=1 AND t.is_available=1 AND t.vendor_id=%s AND t.status IN ('available','assigned')
            ORDER BY t.plate_number""", (vid,))
        for t in avail_trucks:
            cnt = db_1("SELECT COUNT(*) as c FROM truck_requests WHERE assigned_truck_id=%s AND status_id IN (2,3)", (t["id"],))
            t["active_requests"] = cnt.get("c", 0) if cnt else 0
    drivers = None
    if vid is not None:
        drivers = [_driver_public(d) for d in _driver_rows(vid, active_only=True)]
    groups = {}
    for r in rows:
        key = trip_base(r.get("trip_id")) or f"req-{r['id']}"
        groups.setdefault(key, []).append(r)
    out = []
    for key, rs in groups.items():
        rs.sort(key=lambda x: (x.get("drop_sequence") is None, x.get("drop_sequence") or 0, x["id"]))
        first = rs[0]
        truck = None
        trow = trucks_by_id.get(first.get("assigned_truck_id")) if first.get("assigned_truck_id") else None
        if trow:
            truck = {"id": trow["id"], "plate_number": trow["plate_number"], "driver_name": trow.get("driver_name", ""),
                     "driver_phone": trow.get("driver_phone", ""), "status": trow.get("status")}
        out.append(_trip_payload(key, rs, truck, avail_trucks, drivers,
                                 _driver_public(_driver_row(first.get("driver_account_id")))
                                 if first.get("driver_account_id") else None))
    out.sort(key=lambda x: str(x.get("final_call_datetime") or x.get("call_datetime") or "9999-12-31").replace("T", " "))
    return out

def _truck_driver_account(truck_id):
    """The active Driver / Fleet account of a truck (one per truck)."""
    if LOCAL_MODE:
        acc = sorted((d for d in _store["driver_accounts"] if d.get("truck_id") == truck_id and d.get("is_active", True)),
                     key=lambda d: d["id"])
        return acc[0]["id"] if acc else None
    row = db_1("SELECT id FROM driver_accounts WHERE truck_id=%s AND is_active=1 ORDER BY id LIMIT 1", (truck_id,))
    return row.get("id") if row else None

@app.post("/api/trips/{trip_id}/assign-truck")
async def assign_trip_truck(trip_id: str, request: Request):
    """Truck plate # picked on the Masterlist Edit window. An Allocated trip gets the truck's
    Driver / Fleet account as its driver (so the trip shows in that driver's scanning app) and
    stays Allocated - only the driver's Depart makes it In Transit. Without a Final Call the
    driver is kept as planned, like on Vendor Truck Assignment. A trip already on the road can
    only change truck when it has no driver account (older trips)."""
    u, vid = require_vendor_or_admin(request)
    body = await request.json()
    truck_id = body.get("truck_id")
    if not truck_id: raise HTTPException(400, "truck_id required")
    try:
        truck_id = int(truck_id)
    except (TypeError, ValueError):
        raise HTTPException(400, "truck_id must be a number")
    base = trip_base(trip_id) or trip_id
    rows = [r for r in _rows_for_base(base) if r.get("status_id") in (2, 3) and _owned_by_vendor(r, vid)]
    if not rows:
        raise HTTPException(404, "No active requests for this trip")
    if any(r.get("status_id") == 3 for r in rows):
        if any(r.get("driver_account_id") for r in rows):
            raise HTTPException(400, "This trip is already on the road with its driver - its truck cannot be changed here")
        return _assign_truck_core(u, vid, trip_id, truck_id, keep_status=True)
    if any(r.get(m) for r in rows for m in MILESTONE_FIELDS) and not any(r.get("assigned_truck_id") == truck_id for r in rows):
        raise HTTPException(400, "The driver has already started this trip - remove the driver on the Masterlist first")
    did = _truck_driver_account(truck_id)
    if not did:
        plate = _truck_plate(truck_id) or "This truck"
        raise HTTPException(400, f"{plate} has no active Driver / Fleet account - create one on Fleet Management first, "
                                 "so the driver can see the trip in the scanning app")
    out = _assign_or_plan(u, vid, base, did, [r for r in _trip_assign_rows(base, vid)])
    out["via_truck"] = True
    return out

def _assign_truck_core(u, vid, trip_id, truck_id, keep_status=False):
    """Put a truck on a trip: drop sequence, rates and truck status.
    keep_status leaves the rows at Allocated (2) - that is what the driver
    assignment does; the plain truck assignment moves them to In Transit (3)."""
    try:
        truck_id = int(truck_id)
    except (TypeError, ValueError):
        raise HTTPException(400, "truck_id must be a number")
    email = u.get("email", "")
    if LOCAL_MODE:
        truck = next((t for t in _store["trucks"] if t["id"] == truck_id), None)
        if not truck:
            raise HTTPException(404, "Truck not found")
        if vid is not None and truck.get("vendor_id") != vid:
            raise HTTPException(403, "Not your vendor's truck")
        if not truck.get("is_available", True):
            raise HTTPException(400, "Truck is not available")
        reqs = [r for r in _store["truck_requests"]
                if r.get("status_id") in (2, 3) and trip_base(r.get("trip_id")) == trip_base(trip_id)
                and _owned_by_vendor(r, vid)]
        if not reqs and trip_id.startswith("req-"):
            try: single_id = int(trip_id[4:])
            except ValueError: single_id = None
            if single_id:
                single = next((r for r in _store["truck_requests"] if r["id"] == single_id and r.get("status_id") in (2, 3)), None)
                if single and _owned_by_vendor(single, vid): reqs = [single]
        if not reqs: raise HTTPException(404, "No active requests for this trip")
        trip_vid = next((r.get("vendor_id") for r in reqs if r.get("vendor_id")), None)
        if trip_vid is not None and truck.get("vendor_id") != trip_vid:
            raise HTTPException(403, "Trip belongs to a different vendor")
        old_tids = {r.get("assigned_truck_id") for r in reqs
                    if r.get("assigned_truck_id") and r["assigned_truck_id"] != truck_id}
        # Drop numbers are per trip (1..n), even when the truck already carries another trip.
        start = 1
        ordered = sorted(reqs, key=lambda x: (x.get("drop_sequence") is None, x.get("drop_sequence") or 0, x["id"]))
        want_tt = next((r.get("truck_type_id") for r in ordered if r.get("truck_type_id") is not None), None)
        if want_tt is not None and truck.get("truck_type_id") != want_tt:
            tt_name = next((x["name"] for x in _store["truck_types"] if x["id"] == want_tt), str(want_tt))
            raise HTTPException(400, f"Truck type does not match this trip ({tt_name} required)")
        for i, r in enumerate(ordered):
            r["assigned_truck_id"] = truck_id
            r["drop_sequence"] = start + i
            if not keep_status and r.get("status_id") == 2: r["status_id"] = 3
            r["updated_by"] = email
            r["updated_at"] = nows()
        truck["status"] = "assigned"
        for ot in old_tids:
            freeze_trip_ids_on_truck(ot)
            remaining = [x for x in _store["truck_requests"] if x.get("assigned_truck_id") == ot and x.get("status_id") in (2, 3)]
            if remaining:
                recalculate_trip_rates(ot)
            else:
                for t in _store["trucks"]:
                    if t["id"] == ot: t["status"] = "available"; break
        freeze_trip_ids_on_truck(truck_id)
        recalculate_trip_rates(truck_id)
        return {"ok": True, "truck_id": truck_id, "assigned": len(ordered),
                "status_id": 2 if keep_status else 3}

    truck = db_1("SELECT id, vendor_id, is_available, truck_type_id FROM trucks WHERE id=%s AND is_active=1", (truck_id,))
    if not truck:
        raise HTTPException(404, "Truck not found")
    if vid is not None and truck.get("vendor_id") != vid:
        raise HTTPException(403, "Not your vendor's truck")
    if not truck.get("is_available", True):
        raise HTTPException(400, "Truck is not available")
    if trip_id.startswith("req-"):
        try: single_id = int(trip_id[4:])
        except ValueError: single_id = None
        if not single_id: raise HTTPException(404, "No active requests for this trip")
        rows = db_q("SELECT id, drop_sequence, assigned_truck_id, vendor_id, status_id, truck_type_id FROM truck_requests WHERE id=%s AND status_id IN (2,3)", (single_id,))
    else:
        want = trip_base(trip_id)
        active_rows = db_q("SELECT id, drop_sequence, assigned_truck_id, vendor_id, status_id, trip_id, truck_type_id FROM truck_requests WHERE status_id IN (2,3) AND trip_id IS NOT NULL", ())
        rows = [r for r in active_rows if trip_base(r.get("trip_id")) == want]
    if vid is not None:
        reqs = [r for r in rows if r.get("vendor_id") == vid
                or (r.get("assigned_truck_id") and (db_1("SELECT vendor_id FROM trucks WHERE id=%s", (r["assigned_truck_id"],)) or {}).get("vendor_id") == vid)]
    else:
        reqs = rows
    if not reqs: raise HTTPException(404, "No active requests for this trip")
    trip_vid = next((r.get("vendor_id") for r in reqs if r.get("vendor_id")), None)
    if trip_vid is not None and truck.get("vendor_id") != trip_vid:
        raise HTTPException(403, "Trip belongs to a different vendor")
    old_tids = {r.get("assigned_truck_id") for r in reqs
                if r.get("assigned_truck_id") and r["assigned_truck_id"] != truck_id}
    # Drop numbers are per trip (1..n), even when the truck already carries another trip.
    start = 1
    ordered = sorted(reqs, key=lambda x: (x.get("drop_sequence") is None, x.get("drop_sequence") or 0, x["id"]))
    want_tt = next((r.get("truck_type_id") for r in ordered if r.get("truck_type_id") is not None), None)
    if want_tt is not None and truck.get("truck_type_id") != want_tt:
        tt_row = db_1("SELECT name FROM truck_types WHERE id=%s", (want_tt,))
        tt_name = (tt_row or {}).get("name") or str(want_tt)
        raise HTTPException(400, f"Truck type does not match this trip ({tt_name} required)")
    for i, r in enumerate(ordered):
        if keep_status:
            db_x("""UPDATE truck_requests SET assigned_truck_id=%s, drop_sequence=%s,
                updated_by=%s, updated_at=NOW() WHERE id=%s""",
                 (truck_id, start + i, email, r["id"]))
        else:
            db_x("""UPDATE truck_requests SET assigned_truck_id=%s, drop_sequence=%s,
                status_id=IF(status_id=2,3,status_id), updated_by=%s, updated_at=NOW() WHERE id=%s""",
                 (truck_id, start + i, email, r["id"]))
    db_x("UPDATE trucks SET status='assigned' WHERE id=%s", (truck_id,))
    for ot in old_tids:
        freeze_trip_ids_on_truck(ot)
        cnt = db_1("SELECT COUNT(*) as c FROM truck_requests WHERE assigned_truck_id=%s AND status_id IN (2,3)", (ot,))
        if cnt and cnt.get("c"):
            recalculate_trip_rates(ot)
        else:
            db_x("UPDATE trucks SET status='available' WHERE id=%s", (ot,))
    freeze_trip_ids_on_truck(truck_id)
    recalculate_trip_rates(truck_id)
    return {"ok": True, "truck_id": truck_id, "assigned": len(ordered),
            "status_id": 2 if keep_status else 3}

def _free_truck_assignment(rids, email):
    """Take the truck back off the given requests so the trip can be assigned
    again, and put the truck's own bookkeeping straight."""
    if not rids:
        return []
    marks = ",".join(["%s"] * len(rids))
    if LOCAL_MODE:
        gone = {}
        for x in _store["truck_requests"]:
            if x["id"] in rids:
                tid = x.get("assigned_truck_id")
                if tid:
                    gone.setdefault(tid, []).append(x.get("drop_sequence"))
                x["assigned_truck_id"] = None
                x["drop_sequence"] = None
                x["updated_by"] = email
                x["updated_at"] = nows()
        for tid, seqs in gone.items():
            rem = [x for x in _store["truck_requests"] if x.get("assigned_truck_id") == tid]
            actives = [x for x in rem if x.get("status_id") in (2, 3)]
            if not actives:
                for t in _store["trucks"]:
                    if t["id"] == tid:
                        t["status"] = "available"
                        break
            else:
                recalculate_trip_rates(tid)
        return list(gone)
    found = db_q(f"SELECT id, assigned_truck_id, drop_sequence FROM truck_requests WHERE id IN ({marks})",
                 tuple(rids))
    gone = {}
    for r in found:
        tid = r.get("assigned_truck_id")
        if tid:
            gone.setdefault(tid, []).append(r.get("drop_sequence"))
    db_x(f"""UPDATE truck_requests SET assigned_truck_id=NULL, drop_sequence=NULL,
        updated_by=%s, updated_at=NOW() WHERE id IN ({marks})""",
         (email,) + tuple(rids))
    for tid, seqs in gone.items():
        cnt = db_1("SELECT COUNT(*) as c FROM truck_requests WHERE assigned_truck_id=%s AND status_id IN (2,3)", (tid,))
        if not (cnt and cnt.get("c")):
            db_x("UPDATE trucks SET status='available' WHERE id=%s", (tid,))
        else:
            recalculate_trip_rates(tid)
    return list(gone)

@app.post("/api/pending-allocations/{pid}/reject")
async def reject_alloc(pid: int, request: Request):
    user = get_user(request)
    if LOCAL_MODE:
        pa0 = next((p for p in _store["pending_allocations"] if p["id"] == pid), None)
    else:
        pa0 = db_1("SELECT truck_request_id FROM pending_allocations WHERE id=%s", (pid,))
    rid0 = (pa0 or {}).get("truck_request_id")
    prev = _status_row(rid0) if rid0 else None
    res = await _reject_alloc_core(pid, request)
    if rid0:
        _log_status(rid0, (prev or {}).get("status_id"), _status_of(rid0), "Pending Allocation: rejected", user.get("email", ""))
        _alert_status_change(user, rid0, prev)
    return res

async def _reject_alloc_core(pid: int, request: Request):
    user = get_user(request)
    body = await request.json()
    reason = body.get("reason", "Rejected")
    if LOCAL_MODE:
        for pa in _store["pending_allocations"]:
            if pa["id"] == pid:
                pa["is_accepted"] = False; pa["allocated_by"] = user["email"]; pa["allocated_at"] = nows(); pa["suggestion_reason"] = reason
                for r in _store["truck_requests"]:
                    if r["id"] == pa["truck_request_id"]:
                        r["status_id"] = 5
                        r["cancellation_date"] = date.today().isoformat()
                        tid = r.get("assigned_truck_id")
                        if tid:
                            peers = [x for x in _store["truck_requests"] if x.get("assigned_truck_id") == tid]
                            _ensure_trip_id_before_terminal(r, peers)
                            archive_truck_requests(tid, user["email"])
                            remaining = [x for x in _store["truck_requests"] if x.get("assigned_truck_id") == tid and x.get("status_id") not in (4, 5, 7)]
                            if not remaining:
                                for t in _store["trucks"]:
                                    if t["id"] == tid: t["status"] = "available"; break
                        break
                return {"ok": True}
        raise HTTPException(404, "Not found")
    db_x("UPDATE pending_allocations SET is_accepted=0,allocated_by=%s,allocated_at=NOW(),suggestion_reason=%s WHERE id=%s", (user["email"], reason, pid))
    pa = db_1("SELECT truck_request_id FROM pending_allocations WHERE id=%s", (pid,))
    if not pa: raise HTTPException(404, "Pending allocation not found")
    if pa:
        db_x("UPDATE truck_requests SET status_id=5, cancellation_date=COALESCE(cancellation_date, CURDATE()) WHERE id=%s", (pa["truck_request_id"],))
        req = db_1("""SELECT id, request_number, status_id, drop_sequence, trip_id,
            account_id, assigned_truck_id FROM truck_requests WHERE id=%s""", (pa["truck_request_id"],))
        if req and req.get("assigned_truck_id") and not req.get("trip_id"):
            peers = db_q("""SELECT id, request_number, status_id, drop_sequence, trip_id,
                account_id, assigned_truck_id FROM truck_requests WHERE assigned_truck_id=%s""",
                (req["assigned_truck_id"],))
            _ensure_trip_id_before_terminal(req, peers)
            if req.get("trip_id"):
                db_x("UPDATE truck_requests SET trip_id=%s WHERE id=%s AND trip_id IS NULL", (req["trip_id"], pa["truck_request_id"]))
        if req and req.get("assigned_truck_id"):
            archive_truck_requests(req["assigned_truck_id"], user["email"])
            remaining = db_1("SELECT COUNT(*) as c FROM truck_requests WHERE assigned_truck_id=%s AND status_id NOT IN (4,5,7)", (req["assigned_truck_id"],))
            if remaining and remaining.get("c", 0) == 0:
                db_x("UPDATE trucks SET status='available' WHERE id=%s", (req["assigned_truck_id"],))
    return {"ok": True}

# ---------------------------------------------------------------------------
# Attachments
# ---------------------------------------------------------------------------

def _obj_storage_on() -> bool:
    return bool(os.environ.get("OBJECT_STORAGE_BUCKET", ""))

def _att_content_type(raw: str) -> str:
    ctype = (raw or "").split(";")[0].strip().lower()
    if ctype in ("text/html", "image/svg+xml", "application/xhtml+xml", "text/xml"):
        return "application/octet-stream"
    return ctype or "application/octet-stream"

def _is_object_key(path: str) -> bool:
    return bool(path) and not os.path.isabs(path) and _obj_storage_on()

def _delete_att_file(path: str) -> None:
    if not path:
        return
    if _is_object_key(path):
        try:
            obj_storage.delete(path)
        except Exception:
            pass
        return
    try:
        if os.path.exists(path):
            os.remove(path)
    except OSError:
        pass

async def _save_att_bytes(rid: int, fn: str, content: bytes, ctype: str) -> str:
    if _obj_storage_on():
        try:
            key = obj_storage.safe_key("attachments", str(rid), fn)
        except ValueError:
            raise HTTPException(400, "Invalid filename")
        await run_in_threadpool(obj_storage.put_bytes, key, content, content_type=ctype)
        return key
    fp = os.path.join(_store["_upload"], fn)
    with open(fp, "wb") as f:
        f.write(content)
    return fp

# Attachments: no limit on the number of files, only on their total size per request.
ATTACH_MAX_BYTES = 25 * 1024 * 1024

def _mb(n):
    return f"{n / 1048576:.1f} MB"

def _check_attach_room(existing, size):
    used = sum(int(a.get("file_size") or 0) for a in existing)
    if used + size > ATTACH_MAX_BYTES:
        raise HTTPException(400, f"Max 25 MB of files per request: {_mb(used)} used, "
                                 f"{_mb(max(0, ATTACH_MAX_BYTES - used))} left, this file is {_mb(size)}")

@app.post("/api/requests/{rid}/attachments")
async def upload_att(rid: int, request: Request, file: UploadFile = File(...)):
    scope_vid, user = vendor_scope(request)
    if scope_vid is not None:
        req_row = next((r for r in _store["truck_requests"] if r["id"] == rid), None) if LOCAL_MODE \
            else db_1("SELECT vendor_id, assigned_truck_id FROM truck_requests WHERE id=%s", (rid,))
        if not req_row or not _owned_by_vendor(req_row, scope_vid): raise HTTPException(404, "Not found")
    if LOCAL_MODE:
        existing = [a for a in _store["attachments"] if a.get("truck_request_id") == rid]
        content = await file.read()
        _check_attach_room(existing, len(content))
        fid = uuid.uuid4().hex
        raw_ext = os.path.splitext(file.filename or "")[1].lower()
        ext = raw_ext if (len(raw_ext) <= 9 and raw_ext.startswith(".") and raw_ext[1:].isalnum()) else ""
        fn = f"{fid}{ext}"
        ctype = _att_content_type(file.content_type)
        fp = await _save_att_bytes(rid, fn, content, ctype)
        aid = nid("attachments")
        att = {"id": aid, "truck_request_id": rid, "filename": fn, "original_filename": file.filename or "unknown", "file_size": len(content), "file_type": ctype, "storage_path": fp, "uploaded_by": user["email"], "source": "manual", "created_at": nows()}
        _store["attachments"].append(att)
        return row2d(att)
    existing = db_q("SELECT * FROM truck_request_attachments WHERE truck_request_id=%s", (rid,))
    content = await file.read()
    _check_attach_room(existing, len(content))
    fid = uuid.uuid4().hex
    raw_ext = os.path.splitext(file.filename or "")[1].lower()
    ext = raw_ext if (len(raw_ext) <= 9 and raw_ext.startswith(".") and raw_ext[1:].isalnum()) else ""
    fn = f"{fid}{ext}"
    ctype = _att_content_type(file.content_type)
    fp = await _save_att_bytes(rid, fn, content, ctype)
    aid = db_i("""INSERT INTO truck_request_attachments (truck_request_id,filename,original_filename,file_size,file_type,storage_path,uploaded_by,source)
        VALUES (%s,%s,%s,%s,%s,%s,%s,'manual')""", (rid, fn, file.filename or "unknown", len(content), ctype, fp, user["email"]))
    return db_1("SELECT * FROM truck_request_attachments WHERE id=%s", (aid,))

def _att_for_viewer(aid: int, request: Request):
    """One attachment, if the caller may see it (vendors only their own requests' files)."""
    scope_vid, _ = vendor_scope(request)
    if LOCAL_MODE:
        att = next((a for a in _store["attachments"] if a["id"] == aid), None)
    else:
        att = db_1("SELECT * FROM truck_request_attachments WHERE id=%s", (aid,))
    if not att:
        raise HTTPException(404, "Not found")
    if scope_vid is not None:
        rid = att.get("truck_request_id")
        req_row = next((r for r in _store["truck_requests"] if r["id"] == rid), None) if LOCAL_MODE \
            else db_1("SELECT vendor_id, assigned_truck_id FROM truck_requests WHERE id=%s", (rid,))
        if not req_row or not _owned_by_vendor(req_row, scope_vid): raise HTTPException(404, "Not found")
    return att

@app.get("/api/attachments/{aid}/download")
def download_att(aid: int, request: Request, inline: int = 0):
    """inline=1 shows a photo / PDF in the browser (the Preview window); other files always download."""
    att = _att_for_viewer(aid, request)
    return _att_file_response(_att_with_type(att), inline=bool(inline))

ATT_EXT_TYPES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp",
                 ".gif": "image/gif", ".heic": "image/heic", ".heif": "image/heif", ".pdf": "application/pdf"}

def _att_with_type(att):
    """Files uploaded without a proper type (e.g. 'application/octet-stream' from some phones)
    get it from the file name's extension, so photos and PDFs can still be previewed."""
    media = (att.get("file_type") or "").lower()
    if media in INLINE_SAFE_TYPES:
        return att
    ext = os.path.splitext(str(att.get("original_filename") or att.get("filename") or ""))[1].lower()
    if ext in ATT_EXT_TYPES and media in ("", "application/octet-stream", "binary/octet-stream", "application/x-download"):
        return dict(att, file_type=ATT_EXT_TYPES[ext])
    return att

def _att_bytes(att) -> bytes:
    path = att.get("storage_path", "")
    try:
        if _is_object_key(path):
            return obj_storage.get_bytes(path)
        with open(path, "rb") as f:
            return f.read()
    except Exception:
        raise HTTPException(404, "File missing")

ATT_PREVIEW_ROWS, ATT_PREVIEW_COLS, ATT_PREVIEW_SHEETS, ATT_PREVIEW_TEXT = 100, 30, 5, 20000
ATT_PREVIEW_UNZIPPED_MAX = 150 * 1024 * 1024   # .xlsx / .docx: total unpacked size allowed for a preview

def _pv_cell(v):
    if v is None: return ""
    if isinstance(v, datetime): return v.strftime("%Y-%m-%d %H:%M") if (v.hour or v.minute) else v.strftime("%Y-%m-%d")
    if isinstance(v, date): return v.strftime("%Y-%m-%d")
    if isinstance(v, float) and v.is_integer(): return str(int(v))
    return str(v)[:200]

def _pv_text(content: bytes) -> str:
    for enc in ("utf-8-sig", "utf-16", "gb18030", "cp1252"):
        try:
            if enc == "utf-16" and content[:2] not in (b"\xff\xfe", b"\xfe\xff"): continue
            return content.decode(enc)
        except (UnicodeDecodeError, UnicodeError):
            continue
    return content.decode("utf-8", "replace")

def _att_preview_data(att):
    """What the Preview window shows for one attachment: photos / PDFs are shown by the browser
    itself; spreadsheets, CSV, text and Word files are read here (first rows / first part only)."""
    att = _att_with_type(att)
    media = (att.get("file_type") or "").lower()
    name = str(att.get("original_filename") or att.get("filename") or "file")
    ext = os.path.splitext(name)[1].lower()
    out = {"id": att.get("id"), "name": name, "size": att.get("file_size") or 0, "file_type": media}
    if media.startswith("image/"):
        # HEIC photos only show in Safari; others get the download button.
        return dict(out, kind="image")
    if media == "application/pdf":
        return dict(out, kind="pdf")
    if ext in (".xlsx", ".xlsm", ".csv", ".txt", ".log", ".json", ".docx", ".tsv"):
        content = _att_bytes(att)
        try:
            if ext in (".xlsx", ".xlsm", ".docx"):
                # Zip-based files: refuse ones that unpack to far more than they weigh (zip bombs).
                import zipfile
                with zipfile.ZipFile(io.BytesIO(content)) as z:
                    if sum(i.file_size for i in z.infolist()) > ATT_PREVIEW_UNZIPPED_MAX:
                        return dict(out, kind="none", reason="This file is too large to preview - download it to open it.")
            if ext in (".xlsx", ".xlsm"):
                import openpyxl
                wb = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
                sheets = []
                for ws in wb.worksheets[:ATT_PREVIEW_SHEETS]:
                    _xl_full_sheet(ws)
                    rows, more = [], False
                    for r in ws.iter_rows(values_only=True):
                        if len(rows) >= ATT_PREVIEW_ROWS: more = True; break
                        cells = [_pv_cell(v) for v in r[:ATT_PREVIEW_COLS]]
                        while cells and cells[-1] == "": cells.pop()
                        rows.append(cells)
                    while rows and not rows[-1]: rows.pop()
                    sheets.append({"name": ws.title, "rows": rows, "more": more})
                wb.close()
                return dict(out, kind="table", sheets=sheets, more_sheets=len(wb.sheetnames) > ATT_PREVIEW_SHEETS)
            if ext in (".csv", ".tsv"):
                text = _pv_text(content)
                delim = "\t" if ext == ".tsv" else ","
                rows, more = [], False
                for r in csv.reader(io.StringIO(text), delimiter=delim):
                    if len(rows) >= ATT_PREVIEW_ROWS: more = True; break
                    rows.append([c[:200] for c in r[:ATT_PREVIEW_COLS]])
                return dict(out, kind="table", sheets=[{"name": name, "rows": rows, "more": more}], more_sheets=False)
            if ext == ".docx":
                import zipfile
                from xml.etree import ElementTree as ET
                ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
                with zipfile.ZipFile(io.BytesIO(content)) as z:
                    root = ET.fromstring(z.read("word/document.xml"))
                paras = []
                for p in root.iter(ns + "p"):
                    paras.append("".join(t.text or "" for t in p.iter(ns + "t")))
                text = "\n".join(paras).strip()
            else:
                text = _pv_text(content)
            return dict(out, kind="text", text=text[:ATT_PREVIEW_TEXT], more=len(text) > ATT_PREVIEW_TEXT)
        except HTTPException:
            raise
        except Exception:
            return dict(out, kind="none", reason="This file could not be read for a preview - download it to open it.")
    return dict(out, kind="none", reason="No preview for this type of file - download it to open it.")

@app.get("/api/attachments/{aid}/preview")
def preview_att(aid: int, request: Request):
    """Preview of an attachment before downloading it (see _att_preview_data)."""
    return _att_preview_data(_att_for_viewer(aid, request))

INLINE_SAFE_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif", "image/heic", "image/heif", "application/pdf"}

def _att_file_response(att, inline=False):
    """The stored file of one attachment, as a download (or shown in place when inline).
    Only photos and PDFs are ever shown in place; anything else is always a download."""
    path = att.get("storage_path", "")
    filename = att.get("original_filename") or att.get("filename") or "download"
    media = att.get("file_type") or "application/octet-stream"
    inline = bool(inline) and media in INLINE_SAFE_TYPES
    nosniff = {"X-Content-Type-Options": "nosniff"}
    if _is_object_key(path):
        try:
            if not obj_storage.exists(path):
                raise HTTPException(404, "File missing")
            data = obj_storage.get_bytes(path)
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(404, "File missing")
        safe_name = filename.replace('"', "")
        ascii_name = safe_name.encode("ascii", "replace").decode("ascii").replace("?", "_")
        return Response(
            data,
            media_type=media,
            headers={"Content-Disposition": f'{"inline" if inline else "attachment"}; filename="{ascii_name}"; filename*=UTF-8\'\'{quote(safe_name)}', **nosniff},
        )
    if not path or not os.path.exists(path):
        raise HTTPException(404, "File missing")
    if inline:
        safe_name = quote(filename.replace('"', ""))
        return FileResponse(path, media_type=media, headers={"Content-Disposition": f"inline; filename*=UTF-8''{safe_name}", **nosniff})
    return FileResponse(path, filename=filename, media_type=media, headers=nosniff)

@app.delete("/api/attachments/{aid}")
def delete_att(aid: int, request: Request):
    scope_vid, _ = vendor_scope(request)
    if LOCAL_MODE:
        att = next((a for a in _store["attachments"] if a["id"] == aid), None)
        if att and scope_vid is not None:
            req_row = next((r for r in _store["truck_requests"] if r["id"] == att.get("truck_request_id")), None)
            if not req_row or not _owned_by_vendor(req_row, scope_vid):
                raise HTTPException(404, "Not found")
        if att:
            _delete_att_file(att.get("storage_path", ""))
        _store["attachments"] = [a for a in _store["attachments"] if a["id"] != aid]
        return {"ok": True}
    att = db_1("SELECT * FROM truck_request_attachments WHERE id=%s", (aid,))
    if att and scope_vid is not None:
        req_row = db_1("SELECT vendor_id, assigned_truck_id FROM truck_requests WHERE id=%s", (att.get("truck_request_id"),))
        if not req_row or not _owned_by_vendor(req_row, scope_vid):
            raise HTTPException(404, "Not found")
    if att:
        _delete_att_file(att.get("storage_path", ""))
    db_x("DELETE FROM truck_request_attachments WHERE id=%s", (aid,))
    return {"ok": True}

# ---------------------------------------------------------------------------
# Manifest files — one Excel per truck request, IDs taken from its key column
# ---------------------------------------------------------------------------

MANIFEST_KEYWORDS = ("bag", "carton", "gunny", "sack", "箱号", "箱號", "袋号", "袋號")
MANIFEST_ID_WORDS = ("no", "number", "id", "code", "barcode", "label", "#", "号", "號")
# Columns that mention a bag/carton but hold a measurement or a count, not the ID.
MANIFEST_NOT_ID = ("size", "weight", "volume", "qty", "quantity", "count", "total", "sum",
                   "dimension", "type", "pcs", "计数", "數", "数", "尺寸", "重量", "体积", "體積")
MANIFEST_ID_HEADERS = {"id", "code", "referenceno", "reference", "trackingno", "trackingnumber",
                       "barcode", "manifestid", "itemno", "slipno"}
# Labels pivot tables and totals rows put in the key column.
MANIFEST_JUNK = {"(blank)", "(空白)", "blank", "总计", "總計", "合计", "合計", "grand total", "total", "sum"}
MANIFEST_MAX = 10 * 1024 * 1024
# A full 10MB packing list can hold well over 100k rows; keep every unique ID it has.
MANIFEST_MAX_IDS = 300000
MANIFEST_HEADER_SCAN = 30          # rows searched for the header on every sheet
MANIFEST_GAP_STOP = 2000           # stop reading after this many empty rows in a row
MANIFEST_MAX_ROWS = 500000

def _manifest_header_score(h):
    """How sure we are that a header cell names the bag/carton/gunny/sack ID column."""
    t = str(h or "").strip().lower()
    if not t:
        return 0
    has_kw = any(k in t for k in MANIFEST_KEYWORDS)
    if has_kw:
        if any(x in t for x in MANIFEST_NOT_ID):
            return 0
        words = re.findall(r"[a-z]+|#|[号號]", t)
        return 3 if any(w in MANIFEST_ID_WORDS for w in words) else 2
    return 1 if _norm_hdr(h) in MANIFEST_ID_HEADERS else 0

def _manifest_sheet_candidate(ws):
    """(score, rows read, header text, ids) for the best key column on one sheet, or None.

    The header does not have to be on row 1: titles, blank rows and pivot-table
    headers above it are skipped."""
    best = None
    for r_idx, row in enumerate(ws.iter_rows(min_row=1, max_row=MANIFEST_HEADER_SCAN, values_only=True), start=1):
        for c_idx, h in enumerate(row or (), start=1):
            sc = _manifest_header_score(h)
            if sc and (best is None or sc > best[0]):
                best = (sc, r_idx, c_idx, str(h).strip())
        if best and best[0] >= 3:
            break
    if not best:
        return None
    sc, hr, col, htxt = best
    ids, seen, gap, n = [], set(), 0, 0
    for (v,) in ws.iter_rows(min_row=hr + 1, min_col=col, max_col=col, values_only=True):
        n += 1
        if n > MANIFEST_MAX_ROWS:
            break
        if v is None or (isinstance(v, str) and not v.strip()):
            gap += 1
            if gap >= MANIFEST_GAP_STOP:
                break
            continue
        gap = 0
        if isinstance(v, float) and v.is_integer():
            v = int(v)
        sv = str(v).strip()
        k = sv.lower()
        if k in MANIFEST_JUNK or k == htxt.lower():
            continue
        if k in seen:
            continue
        seen.add(k)
        ids.append(sv)
        if len(ids) > MANIFEST_MAX_IDS:
            raise HTTPException(400, f"Too many IDs in the file (max {MANIFEST_MAX_IDS:,})")
    if not ids:
        return None
    return (sc, n, htxt, ids)

MANIFEST_EXTS = (".xlsx", ".xlsm", ".csv")

def _xl_full_sheet(ws):
    """Read the whole sheet, not just the size the file declares. Some exporting tools
    write a wrong size (e.g. 'A1' for a sheet with thousands of rows); openpyxl's fast
    read-only mode would then see only that one cell and miss the header row."""
    try:
        ws.reset_dimensions()
    except Exception:
        pass

class _CsvSheet:
    """A CSV file seen through the small part of the openpyxl worksheet API the manifest
    reader uses, so CSV and Excel manifests go through exactly the same column finding."""
    title = "CSV"

    def __init__(self, content: bytes):
        text = None
        for enc in ("utf-8-sig", "utf-16", "gb18030", "cp1252"):
            try:
                text = content.decode(enc)
                if enc == "utf-16" and not content[:2] in (b"\xff\xfe", b"\xfe\xff"):
                    continue
                break
            except (UnicodeDecodeError, UnicodeError):
                text = None
        if text is None:
            text = content.decode("latin-1")
        lines = [l for l in text[:50000].splitlines() if l.strip()][:200]
        best, best_score = ",", (0, 0)
        for d in (",", ";", "\t", "|"):
            score = (sum(1 for l in lines if d in l), sum(l.count(d) for l in lines))
            if score > best_score:
                best, best_score = d, score
        self.rows = [[c if c.strip() else None for c in r]
                     for r in csv.reader(io.StringIO(text), delimiter=best)]

    def iter_rows(self, min_row=1, max_row=None, min_col=None, max_col=None, values_only=True):
        end = len(self.rows) if max_row is None else min(max_row, len(self.rows))
        for r in self.rows[min_row - 1:end]:
            if min_col is not None:
                lo, hi = min_col - 1, (max_col if max_col is not None else len(r))
                cells = r[lo:hi]
                cells += [None] * ((hi - lo) - len(cells))
                yield tuple(cells)
            else:
                yield tuple(r)

def _parse_manifest_csv(content: bytes):
    try:
        ws = _CsvSheet(content)
    except Exception:
        raise HTTPException(400, "Cannot read this CSV file - please save it as CSV (comma separated) and try again")
    if not ws.rows:
        raise HTTPException(400, "The CSV file has no rows")
    cand = _manifest_sheet_candidate(ws)
    if not cand:
        raise HTTPException(400, "Could not find a bag / carton / gunny / sack ID column in the CSV file "
                                 "- the header should be e.g. 'Carton No', 'Bag ID' or 'Sack No'")
    return cand[3]

def _parse_manifest(content: bytes, ext: str = ".xlsx"):
    """Read an Excel or CSV manifest and return the unique IDs from its key column.

    Every sheet is checked (not only the one open when the file was saved), and the
    header may sit below title or blank rows. When several sheets have a key column
    the one with the clearest header and the most rows wins - so a raw packing list
    beats a pivot-table summary of it."""
    if ext == ".csv":
        return _parse_manifest_csv(content)
    try:
        from openpyxl import load_workbook
    except ImportError:
        raise HTTPException(500, "Excel support (openpyxl) is not installed on this server")
    try:
        wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    except Exception:
        raise HTTPException(400, "Cannot read this file - please upload a valid Excel workbook (.xlsx)")
    try:
        sheets = list(wb.worksheets)
        if not sheets:
            raise HTTPException(400, "The Excel file has no worksheet")
        for ws in sheets:
            _xl_full_sheet(ws)
        found = []
        for ws in sheets:
            cand = _manifest_sheet_candidate(ws)
            if cand:
                found.append(cand)
    finally:
        try:
            wb.close()
        except Exception:
            pass
    if not found:
        names = ", ".join(str(ws.title) for ws in sheets)
        raise HTTPException(400, "Could not find a bag / carton / gunny / sack ID column in any sheet "
                                 f"({names}) - the header should be e.g. 'Carton No', 'Bag ID' or 'Sack No'")
    found.sort(key=lambda c: (c[0], c[1]), reverse=True)
    return found[0][3]

def _manifest_scope_check(rid, scope_vid):
    if scope_vid is None:
        return
    req_row = next((r for r in _store["truck_requests"] if r["id"] == rid), None) if LOCAL_MODE \
        else db_1("SELECT vendor_id, assigned_truck_id FROM truck_requests WHERE id=%s", (rid,))
    if not req_row or not _owned_by_vendor(req_row, scope_vid):
        raise HTTPException(404, "Not found")

def _manifest_meta(m):
    if not m:
        return None
    if m.get("ids") is not None:
        cnt = len(m.get("ids") or [])
    else:
        cnt = int(m.get("id_count") or 0)
    return {"id": m.get("id"), "original_filename": m.get("original_filename"),
            "file_size": m.get("file_size", 0), "id_count": cnt, "created_at": m.get("created_at")}

def _manifest_request_row(rid):
    if LOCAL_MODE:
        return next((r for r in _store["truck_requests"] if r["id"] == rid), None)
    return db_1("SELECT id, request_number, international_mawb, domestic_mawb FROM truck_requests WHERE id=%s", (rid,))

def _manifest_csv_bytes(req_row, ids) -> bytes:
    """The manifest CSV: the request's MAWBs beside every unique bag/carton/gunny/sack ID."""
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["International MAWB", "Domestic MAWB", "Bag/Carton/Gunny/Sack ID"])
    imawb = str((req_row or {}).get("international_mawb") or "")
    dmawb = str((req_row or {}).get("domestic_mawb") or "")
    for x in ids:
        w.writerow([imawb, dmawb, x])
    return buf.getvalue().encode("utf-8")

def _csv_has_current_mawbs(data: bytes, req_row) -> bool:
    try:
        rows = csv.reader(io.StringIO(data.decode("utf-8", "replace")))
        next(rows, None)
        first = next(rows, None)
        if not first:
            return False
        got = [str(first[0]), str(first[1]) if len(first) > 1 else ""]
        want = [str((req_row or {}).get("international_mawb") or ""),
                str((req_row or {}).get("domestic_mawb") or "")]
        return got == want
    except Exception:
        return False

def _read_att_file(path):
    if not path:
        return None
    try:
        if _is_object_key(path):
            return obj_storage.get_bytes(path)
        if os.path.exists(path):
            with open(path, "rb") as f:
                return f.read()
    except Exception:
        return None
    return None

def _store_manifest_csv(rid, req_row, ids, prev_path=""):
    """Convert the extracted IDs into the manifest CSV and store that file.

    The Excel file that was uploaded is never persisted: only this CSV (MAWBs +
    unique IDs) is written to storage, and any previously stored file for the
    request is removed once the new one is safely in place."""
    csv_bytes = _manifest_csv_bytes(req_row, ids)
    cfn = uuid.uuid4().hex + ".csv"
    if _obj_storage_on():
        try:
            key = obj_storage.safe_key("attachments", str(rid), cfn)
        except ValueError:
            raise HTTPException(400, "Invalid filename")
        obj_storage.put_bytes(key, csv_bytes, content_type="text/csv")
        path = key
    else:
        path = os.path.join(_store["_upload"], cfn)
        with open(path, "wb") as f:
            f.write(csv_bytes)
    if prev_path and prev_path != path:
        _delete_att_file(prev_path)
    name = str((req_row or {}).get("request_number") or f"request-{rid}") + "-manifest.csv"
    return {"filename": cfn, "original_filename": name,
            "file_size": len(csv_bytes), "storage_path": path}

@app.post("/api/requests/{rid}/manifest")
async def upload_manifest(rid: int, request: Request, file: UploadFile = File(...)):
    scope_vid, user = vendor_scope(request)
    _manifest_scope_check(rid, scope_vid)
    if LOCAL_MODE:
        if not any(r["id"] == rid for r in _store["truck_requests"]):
            raise HTTPException(404, "Not found")
        existing = next((m for m in _store["manifests"] if m.get("truck_request_id") == rid), None)
    else:
        if not db_1("SELECT id FROM truck_requests WHERE id=%s", (rid,)):
            raise HTTPException(404, "Not found")
        existing = db_1("SELECT id FROM request_manifests WHERE truck_request_id=%s", (rid,))
    if existing:
        raise HTTPException(400, "A manifest file is already uploaded for this request - delete it first")
    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in MANIFEST_EXTS:
        raise HTTPException(400, "Manifest must be an Excel (.xlsx / .xlsm) or CSV (.csv) file")
    content = await file.read()
    if not content:
        raise HTTPException(400, "The uploaded file is empty")
    if len(content) > MANIFEST_MAX:
        raise HTTPException(400, "Manifest file must be 10MB or smaller")
    ids = await run_in_threadpool(_parse_manifest, content, ext)
    _set_revised_src(rid, "manifest")   # the manifest count becomes the Revised Qty
    req_row = await run_in_threadpool(_manifest_request_row, rid)
    st = await run_in_threadpool(_store_manifest_csv, rid, req_row, ids)
    if LOCAL_MODE:
        m = {"id": nid("manifests"), "truck_request_id": rid,
             "id_count": len(ids), "ids": ids, "uploaded_by": user["email"],
             "created_at": nows(), **st}
        _store["manifests"].append(m)
        return _manifest_meta(m)
    mid = db_i("""INSERT INTO request_manifests (truck_request_id,filename,original_filename,file_size,
        storage_path,id_count,ids_json,uploaded_by) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
        (rid, st["filename"], st["original_filename"], st["file_size"], st["storage_path"],
         len(ids), json.dumps(ids), user["email"]))
    return _manifest_meta(db_1("SELECT * FROM request_manifests WHERE id=%s", (mid,)))

@app.delete("/api/requests/{rid}/manifest")
def delete_manifest(rid: int, request: Request):
    scope_vid, _ = vendor_scope(request)
    _manifest_scope_check(rid, scope_vid)
    if LOCAL_MODE:
        m = next((x for x in _store["manifests"] if x.get("truck_request_id") == rid), None)
        if m:
            _delete_att_file(m.get("storage_path", ""))
            _store["manifests"] = [x for x in _store["manifests"] if x.get("truck_request_id") != rid]
        return {"ok": True}
    m = db_1("SELECT storage_path FROM request_manifests WHERE truck_request_id=%s", (rid,))
    if m:
        _delete_att_file(m.get("storage_path", ""))
        db_x("DELETE FROM request_manifests WHERE truck_request_id=%s", (rid,))
    return {"ok": True}

def _text_xlsx_bytes(rows, title="Sheet1", widths=None) -> bytes:
    """A small Excel file with every cell stored as text (row 1 = bold header), so
    Excel never turns long numeric IDs into 9.3E+12 or 11E-00087 into a number."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter
    wb = Workbook()
    ws = wb.active
    ws.title = title[:31]
    for i, row in enumerate(rows, start=1):
        for c, v in enumerate(row, start=1):
            cell = ws.cell(row=i, column=c, value="" if v is None else str(v))
            cell.data_type = "s"
            cell.number_format = "@"
            if i == 1:
                cell.font = Font(bold=True, color="FFFFFF")
                cell.fill = PatternFill("solid", fgColor="1E40AF")
    ncol = max((len(r) for r in rows), default=1)
    for c in range(1, ncol + 1):
        ws.column_dimensions[get_column_letter(c)].width = (widths or {}).get(c, 24)
    ws.freeze_panes = "A2"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()

@app.get("/api/requests/{rid}/manifest/download")
def download_manifest(rid: int, request: Request, format: str = "xlsx"):
    scope_vid, _ = vendor_scope(request)
    _manifest_scope_check(rid, scope_vid)
    if LOCAL_MODE:
        req_row = next((r for r in _store["truck_requests"] if r["id"] == rid), None)
        m = next((x for x in _store["manifests"] if x.get("truck_request_id") == rid), None)
        ids = list(m.get("ids") or []) if m else []
    else:
        req_row = db_1("SELECT id, request_number, international_mawb, domestic_mawb FROM truck_requests WHERE id=%s", (rid,))
        m = db_1("SELECT id, filename, storage_path, id_count, ids_json FROM request_manifests WHERE truck_request_id=%s", (rid,))
        try:
            ids = json.loads(m.get("ids_json") or "[]") if m else []
        except Exception:
            ids = []
    if not req_row:
        raise HTTPException(404, "Not found")
    if not m:
        raise HTTPException(404, "No manifest file uploaded for this request")
    # The stored file is the manifest CSV itself — serve it as it is. Anything
    # else (an Excel stored by an older release, a missing object, or a CSV whose
    # MAWBs no longer match the request) is rebuilt from the extracted IDs and
    # written back as the CSV, so storage only ever holds the small CSV.
    data = None
    if str(m.get("filename") or "").lower().endswith(".csv"):
        data = _read_att_file(m.get("storage_path") or "")
        if data is not None and not _csv_has_current_mawbs(data, req_row):
            data = None
    if data is None:
        if not ids:
            raw = _read_att_file(m.get("storage_path") or "")
            if raw:
                try:
                    ids = _parse_manifest(raw)
                except HTTPException:
                    ids = []
        if not ids:
            raise HTTPException(404, "The stored manifest file is missing - delete the manifest and upload it again")
        data = _manifest_csv_bytes(req_row, ids)
        st = _store_manifest_csv(rid, req_row, ids, m.get("storage_path") or "")
        if LOCAL_MODE:
            m.update(st)
            m["ids"] = ids
        else:
            db_x("""UPDATE request_manifests SET filename=%s, original_filename=%s, file_size=%s,
                storage_path=%s, id_count=%s, ids_json=%s WHERE id=%s""",
                (st["filename"], st["original_filename"], st["file_size"], st["storage_path"],
                 len(ids), json.dumps(ids), m["id"]))
    stem = str(req_row.get("request_number") or f"request-{rid}") + "-manifest"
    if format == "csv":
        return Response(data, media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{stem}.csv"'})
    # Default: Excel, every cell text (the stored file stays the small CSV).
    rows = list(csv.reader(io.StringIO(data.decode("utf-8-sig", "replace"))))
    return Response(_text_xlsx_bytes(rows, "Manifest", {1: 22, 2: 18, 3: 30}),
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{stem}.xlsx"'})

# ---------------------------------------------------------------------------
# Driver / Fleet accounts and the scanning app (pickup sort + unloading)
# ---------------------------------------------------------------------------

SCAN_SESSION_DAYS = 30
LATE_REASON_MAX = 1000
MILESTONES = (("arrived_pickup_datetime", "Arrived Pickup"),
              ("start_loading_datetime", "Start Loading"),
              ("end_loading_datetime", "End Loading"),
              ("arrived_dest_datetime", "Arrived Destination"),
              ("start_unloading_datetime", "Start Unloading"),
              ("end_unloading_datetime", "End Unloading"))
MILESTONE_FIELDS = [m[0] for m in MILESTONES]
MILESTONE_LABEL = dict(MILESTONES)
SCAN_WRITABLE = set(MILESTONE_FIELDS) | {"late_reason", "driver_account_id", "pickup_scan_key",
                                         "pickup_scan_closed_at", "unload_scan_key",
                                         "unload_scan_closed_at", "status_id", "unloading_remarks", "pickup_remarks",
                                         "revised_qty_src", "pickup_manual_count", "unload_manual_count", "unload_count_ref",
                                         "quantity", "milestone_geo", "pickup_driver_name", "pickup_driver_email",
                                         # Vendor Truck Assignment (before a driver is on the trip)
                                         "planned_driver_account_id", "vendor_id", "trip_id", "truck_type_id", "estimated_cost"}
UNLOADING_REMARKS_MAX = 1000
_SCAN_FROM = """FROM truck_requests tr
    LEFT JOIN accounts a ON tr.account_id=a.id
    LEFT JOIN ports po ON tr.origin_port_id=po.id
    LEFT JOIN ports pd ON tr.destination_port_id=pd.id
    LEFT JOIN departments sdpt ON tr.department_id=sdpt.id"""
_SCAN_SELECT = ("SELECT tr.*, a.name as account_name, po.name as origin_port_name, "
                "pd.name as destination_port_name, sdpt.name as department_name " + _SCAN_FROM)

def _pw_hash(password, salt):
    return hashlib.pbkdf2_hmac("sha256", str(password).encode("utf-8"),
                               bytes.fromhex(salt), 120000).hex()

def _pw_new(password):
    salt = secrets.token_hex(16)
    return _pw_hash(password, salt), salt

def _pw_box():
    """Fernet box for the page password copy the master admin can reveal. The key comes
    from the platform's JWT_SECRET (always injected when deployed), so the database alone
    never holds a readable password."""
    from cryptography.fernet import Fernet
    secret = os.environ.get("JWT_SECRET")
    if not secret:
        if not LOCAL_MODE:
            # Never fall back to a guessable key on a real database: no copy, no reveal.
            raise RuntimeError("JWT_SECRET is not set")
        secret = "local-dev-only:" + os.path.abspath(__file__)
    key = base64.urlsafe_b64encode(hashlib.sha256(("page-password:" + secret).encode("utf-8")).digest())
    return Fernet(key)

def _pw_encrypt(password):
    try:
        return _pw_box().encrypt(str(password).encode("utf-8")).decode("ascii")
    except Exception:
        return None

def _pw_decrypt(token):
    if not token:
        return None
    try:
        return _pw_box().decrypt(str(token).encode("ascii")).decode("utf-8")
    except Exception:
        return None

def _pw_ok(password, hashed, salt):
    if not hashed or not salt:
        return False
    try:
        return secrets.compare_digest(_pw_hash(password, salt), hashed)
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Protected pages: one common password (set / changed / reset by the master admin) in
# front of Fleet Management (with its Driver / Fleet accounts; non-vendor roles), Rate Management, Cost Analysis,
# Trip Utilisation Review and Vendor Speed Performance. Every password change and every
# unlock is written to page_lock_logs, which the app can only add to - never edit or delete.
# ---------------------------------------------------------------------------

PROTECTED_PAGES = {
    "fleet": "Fleet Management",
    "rates": "Rate Card Management",
    "cost": "Cost Analysis",
    "trip-utilisation": "Trip Utilisation Review",
    "evaluation": "Vendor Speed Performance",
}
PAGE_TOKEN_HOURS = 12
PAGE_LOCK_MAX_FAILS = 5
PAGE_LOCK_WINDOW = 15 * 60
PAGE_PW_MIN = 6
_page_lock_fails = {}

def _page_lock_row():
    if LOCAL_MODE:
        return _store.get("page_lock")
    try:
        return db_1("SELECT * FROM page_lock WHERE id=1")
    except Exception:
        return None

def page_lock_enabled(row=None):
    row = row if row is not None else _page_lock_row()
    return bool(row and row.get("password_hash") and row.get("password_salt"))

def page_lock_applies(user, page, row=None):
    if page not in PROTECTED_PAGES or not page_lock_enabled(row):
        return False
    if page == FLEET_PAGE and is_vendor_role(user.get("role", "")):
        return False
    return True

def _client_ip(request):
    fwd = (request.headers.get("X-Forwarded-For") or "").split(",")[0].strip() if request else ""
    return fwd or (request.client.host if request and request.client else "")

def _page_log(event, user, page=None, detail="", request=None):
    rec = {"event_type": event, "page": page or None,
           "page_name": PROTECTED_PAGES.get(page or "", "") or None,
           "user_email": user.get("email", ""), "user_name": user.get("name", ""),
           "user_role": user.get("role", ""), "detail": (detail or "")[:500],
           "ip_address": _client_ip(request)[:64], "created_at": nows()}
    if LOCAL_MODE:
        _store.setdefault("page_lock_logs", [])
        rec["id"] = len(_store["page_lock_logs"]) + 1
        _store["page_lock_logs"].append(rec)
        return
    db_i("""INSERT INTO page_lock_logs (event_type,page,page_name,user_email,user_name,user_role,detail,ip_address,created_at)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
        (rec["event_type"], rec["page"], rec["page_name"], rec["user_email"], rec["user_name"],
         rec["user_role"], rec["detail"], rec["ip_address"], rec["created_at"]))

def _page_token_sig(msg, row):
    key = (str(row.get("password_hash") or "") + ":" + str(row.get("password_salt") or "")).encode()
    return hmac.new(key, msg.encode(), hashlib.sha256).hexdigest()

def _page_token(email, page, row):
    exp = int(time.time()) + PAGE_TOKEN_HOURS * 3600
    msg = f"{email}|{page}|{exp}"
    return base64.urlsafe_b64encode(msg.encode()).decode().rstrip("=") + "." + _page_token_sig(msg, row)

def _page_token_ok(token, email, page, row):
    try:
        b, sig = str(token or "").rsplit(".", 1)
        msg = base64.urlsafe_b64decode(b + "=" * (-len(b) % 4)).decode()
        t_email, t_page, t_exp = msg.rsplit("|", 2)
    except Exception:
        return False
    if t_email != email or t_page != page or int(t_exp) < time.time():
        return False
    return secrets.compare_digest(sig, _page_token_sig(msg, row))

def require_page_unlock(request, page):
    """423 unless the caller unlocked this protected page (when a password is set)."""
    user = get_user(request)
    if _SYNC_USER.get():
        return user
    row = _page_lock_row()
    if page_lock_applies(user, page, row):
        if not _page_token_ok(request.headers.get("X-Page-Token"), user.get("email", ""), page, row):
            raise HTTPException(423, "This page is password protected - enter the page password to open it")
    return user

@app.get("/api/page-lock")
def page_lock_status(request: Request):
    user = get_user(request)
    row = _page_lock_row()
    on = page_lock_enabled(row)
    out = {"enabled": on, "pages": PROTECTED_PAGES,
           "applies": [p for p in PROTECTED_PAGES if page_lock_applies(user, p, row)]}
    if row and has_page(user, SECURITY_PAGE):
        out["updated_at"] = to_gmt8(row.get("updated_at")) if row.get("updated_at") else None
        out["updated_by"] = row.get("updated_by") or ""
        out["can_show"] = bool(on and _pw_decrypt(row.get("password_enc")) is not None)
    return out

@app.post("/api/page-lock/reveal")
def page_lock_reveal(request: Request):
    """The current page password, for roles with Page Password & Logs (asked for when they tick
    Show password). Every reveal is written to the user log."""
    user = require_page(request, "page-security")
    row = _page_lock_row()
    if not page_lock_enabled(row):
        raise HTTPException(404, "No page password is set")
    pw = _pw_decrypt(row.get("password_enc"))
    if pw is None:
        raise HTTPException(409, "The current password was set before it could be shown here - use Reset to set it again, then it can be shown")
    _page_log("PASSWORD_VIEWED", user, None, "Current page password shown", request)
    return {"password": pw}

@app.post("/api/page-lock/unlock")
async def page_lock_unlock(request: Request):
    user = get_user(request)
    body = await request.json()
    page = str(body.get("page") or "")
    if page not in PROTECTED_PAGES:
        raise HTTPException(400, "Unknown page")
    row = _page_lock_row()
    if not page_lock_applies(user, page, row):
        return {"ok": True, "token": None}
    key = user.get("email", "")
    now = time.time()
    fails = [t for t in _page_lock_fails.get(key, []) if now - t < PAGE_LOCK_WINDOW]
    if len(fails) >= PAGE_LOCK_MAX_FAILS:
        _page_lock_fails[key] = fails
        _page_log("ACCESS_BLOCKED", user, page, "Too many wrong passwords - locked for 15 minutes", request)
        raise HTTPException(429, "Too many wrong passwords - try again in 15 minutes")
    if not _pw_ok(str(body.get("password") or ""), row.get("password_hash"), row.get("password_salt")):
        fails.append(now)
        _page_lock_fails[key] = fails
        _page_log("ACCESS_DENIED", user, page, f"Wrong password (attempt {len(fails)} of {PAGE_LOCK_MAX_FAILS})", request)
        raise HTTPException(403, "Wrong password")
    _page_lock_fails.pop(key, None)
    _page_log("ACCESS_GRANTED", user, page, "Opened after entering the page password", request)
    return {"ok": True, "token": _page_token(key, page, row), "expires_in": PAGE_TOKEN_HOURS * 3600}

@app.post("/api/page-lock/password")
async def page_lock_set_password(request: Request):
    user = require_page(request, "page-security")
    body = await request.json()
    action = str(body.get("action") or "").lower()
    new_pw = str(body.get("new_password") or "")
    row = _page_lock_row()
    on = page_lock_enabled(row)
    if action not in ("set", "change", "reset"):
        raise HTTPException(400, "Unknown action")
    if action == "set" and on:
        raise HTTPException(400, "A page password is already set - use Change or Reset")
    if action in ("change", "reset") and not on:
        raise HTTPException(400, "No page password is set yet - use Set password")
    if action == "change" and not _pw_ok(str(body.get("current_password") or ""), row.get("password_hash"), row.get("password_salt")):
        _page_log("PASSWORD_CHANGE_FAILED", user, None, "Current password was wrong", request)
        raise HTTPException(403, "Current password is wrong")
    if len(new_pw) < PAGE_PW_MIN:
        raise HTTPException(400, f"The new password must be at least {PAGE_PW_MIN} characters")
    if new_pw != str(body.get("confirm_password") or ""):
        raise HTTPException(400, "The new password and its confirmation do not match")
    if on and _pw_ok(new_pw, row.get("password_hash"), row.get("password_salt")):
        raise HTTPException(400, "The new password must be different from the current one")
    h, salt = _pw_new(new_pw)
    enc = _pw_encrypt(new_pw)
    stamp = nows()
    if LOCAL_MODE:
        _store["page_lock"] = {"id": 1, "password_hash": h, "password_salt": salt, "password_enc": enc,
                               "updated_by": user.get("email", ""), "updated_at": stamp}
    elif row:
        db_x("UPDATE page_lock SET password_hash=%s, password_salt=%s, password_enc=%s, updated_by=%s, updated_at=%s WHERE id=1",
             (h, salt, enc, user.get("email", ""), stamp))
    else:
        db_x("INSERT INTO page_lock (id,password_hash,password_salt,password_enc,updated_by,updated_at) VALUES (1,%s,%s,%s,%s,%s)",
             (h, salt, enc, user.get("email", ""), stamp))
    ev = {"set": "PASSWORD_SET", "change": "PASSWORD_CHANGED", "reset": "PASSWORD_RESET"}[action]
    _page_log(ev, user, None, {"set": "Page password set", "change": "Page password changed (current password confirmed)",
                               "reset": "Page password reset (current password not needed)"}[action], request)
    return {"ok": True, "updated_at": stamp}

@app.get("/api/page-lock/logs")
def page_lock_logs(request: Request, event_type: Optional[str] = None, page: Optional[str] = None,
                   q: Optional[str] = None, date_from: Optional[str] = None, date_to: Optional[str] = None,
                   limit: int = 2000):
    require_page(request, "page-security")
    limit = max(1, min(int(limit or 2000), 10000))
    if LOCAL_MODE:
        rows = [dict(r) for r in _store.get("page_lock_logs", [])]
    else:
        wh, pa = [], []
        if event_type: wh.append("event_type=%s"); pa.append(event_type)
        if page: wh.append("page=%s"); pa.append(page)
        if date_from: wh.append("DATE(created_at)>=%s"); pa.append(date_from)
        if date_to: wh.append("DATE(created_at)<=%s"); pa.append(date_to)
        if q: wh.append("(user_email LIKE %s OR user_name LIKE %s)"); pa.extend([f"%{q}%", f"%{q}%"])
        rows = db_q(f"SELECT * FROM page_lock_logs {('WHERE ' + ' AND '.join(wh)) if wh else ''} ORDER BY id DESC LIMIT {limit}", tuple(pa))
    if LOCAL_MODE:
        if event_type: rows = [r for r in rows if r.get("event_type") == event_type]
        if page: rows = [r for r in rows if r.get("page") == page]
        if date_from: rows = [r for r in rows if str(r.get("created_at") or "")[:10] >= date_from]
        if date_to: rows = [r for r in rows if str(r.get("created_at") or "")[:10] <= date_to]
        if q:
            ql = q.lower()
            rows = [r for r in rows if ql in (r.get("user_email") or "").lower() or ql in (r.get("user_name") or "").lower()]
        rows = sorted(rows, key=lambda r: r.get("id") or 0, reverse=True)[:limit]
    for r in rows:
        r["created_at"] = to_gmt8(r.get("created_at")) if r.get("created_at") else None
    return {"items": rows}

def _truck_plate(tid):
    if not tid:
        return ""
    if LOCAL_MODE:
        t = next((x for x in _store["trucks"] if x["id"] == tid), None)
        return (t or {}).get("plate_number") or ""
    t = db_1("SELECT plate_number FROM trucks WHERE id=%s", (tid,))
    return (t or {}).get("plate_number") or ""

def _local_truck_type(d):
    t = next((x for x in _store["trucks"] if x["id"] == d.get("truck_id")), None) if d.get("truck_id") else None
    d["truck_type_id"] = (t or {}).get("truck_type_id")
    d["truck_type_name"] = next((tt["name"] for tt in _store["truck_types"] if tt["id"] == d["truck_type_id"]), "") if t else ""

def _driver_public(d):
    if not d:
        return None
    plate = d.get("plate_number")
    if plate is None:
        plate = _truck_plate(d.get("truck_id"))
    return {"id": d.get("id"), "vendor_id": d.get("vendor_id"),
            "username": d.get("username") or "", "driver_name": d.get("driver_name") or "",
            "driver_phone": d.get("driver_phone") or "", "vendor_name": d.get("vendor_name") or "",
            "truck_id": d.get("truck_id"), "plate_number": plate or "",
            "truck_type_id": d.get("truck_type_id"), "truck_type_name": d.get("truck_type_name") or "",
            "is_active": bool(d.get("is_active", 1))}


def _driver_rows(vid=None, active_only=False):
    if LOCAL_MODE:
        rows = [row2d(d) for d in _store["driver_accounts"]]
        if vid is not None:
            rows = [d for d in rows if d.get("vendor_id") == vid]
        if active_only:
            rows = [d for d in rows if d.get("is_active", 1)]
        for d in rows:
            d["plate_number"] = _truck_plate(d.get("truck_id"))
            _local_truck_type(d)
            d["vendor_name"] = next((v["name"] for v in _store["vendors"] if v["id"] == d.get("vendor_id")), "")
        rows.sort(key=lambda d: str(d.get("username") or "").lower())
        return rows
    sql = """SELECT da.*, v.name as vendor_name, tk2.plate_number as plate_number,
        tk2.truck_type_id as truck_type_id, ttd.name as truck_type_name
        FROM driver_accounts da
        LEFT JOIN vendors v ON da.vendor_id=v.id
        LEFT JOIN trucks tk2 ON da.truck_id=tk2.id
        LEFT JOIN truck_types ttd ON tk2.truck_type_id=ttd.id"""
    wh, pa = [], []
    if vid is not None:
        wh.append("da.vendor_id=%s"); pa.append(vid)
    if active_only:
        wh.append("da.is_active=1")
    if wh:
        sql += " WHERE " + " AND ".join(wh)
    sql += " ORDER BY da.username"
    return db_q(sql, tuple(pa))

def _driver_row(did):
    if LOCAL_MODE:
        row = row2d(next((x for x in _store["driver_accounts"] if x["id"] == did), None))
        if row:
            row["plate_number"] = _truck_plate(row.get("truck_id"))
            _local_truck_type(row)
        return row
    return db_1("""SELECT da.*, v.name as vendor_name, tk2.plate_number as plate_number,
        tk2.truck_type_id as truck_type_id, ttd.name as truck_type_name
        FROM driver_accounts da
        LEFT JOIN vendors v ON da.vendor_id=v.id
        LEFT JOIN trucks tk2 ON da.truck_id=tk2.id
        LEFT JOIN truck_types ttd ON tk2.truck_type_id=ttd.id WHERE da.id=%s""", (did,))

def _driver_by_username(u):
    u = str(u or "").strip().lower()
    if not u:
        return None
    if LOCAL_MODE:
        row = row2d(next((x for x in _store["driver_accounts"]
                          if str(x.get("username") or "").lower() == u), None))
        if row:
            row["plate_number"] = _truck_plate(row.get("truck_id"))
            _local_truck_type(row)
        return row
    return db_1("""SELECT da.*, v.name as vendor_name, tk2.plate_number as plate_number,
        tk2.truck_type_id as truck_type_id, ttd.name as truck_type_name
        FROM driver_accounts da
        LEFT JOIN vendors v ON da.vendor_id=v.id
        LEFT JOIN trucks tk2 ON da.truck_id=tk2.id
        LEFT JOIN truck_types ttd ON tk2.truck_type_id=ttd.id WHERE LOWER(da.username)=%s""", (u,))

def _clean_username(raw):
    u = str(raw or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9._@-]{3,100}", u):
        raise HTTPException(400, "Username must be 3-100 characters: letters, numbers, dot, underscore, dash or @")
    return u

def _driver_vendor_ok(vid, want_vid):
    """A vendor caller may only touch its own vendor's driver accounts."""
    if vid is not None and vid != want_vid:
        raise HTTPException(403, "That driver account belongs to another vendor")

def _account_truck(vid, raw):
    """The truck (plate #) a Driver / Fleet account is created for / moved to. It must exist
    first (Fleet Management -> Add Truck); a vendor caller may only use its own trucks."""
    if raw in (0, "0", "", None):
        raise HTTPException(400, "Choose the truck plate # first - add the truck on Fleet Management if it is not listed yet")
    try:
        tid = int(raw)
    except (TypeError, ValueError):
        raise HTTPException(400, "truck_id must be a number")
    if LOCAL_MODE:
        t = next((x for x in _store["trucks"] if x["id"] == tid), None)
    else:
        t = db_1("SELECT id, plate_number, vendor_id, driver_name, driver_phone, is_active FROM trucks WHERE id=%s", (tid,))
    if not t or not t.get("is_active", 1):
        raise HTTPException(400, "Truck not found - add it on Fleet Management first")
    if vid is not None and t.get("vendor_id") != vid:
        raise HTTPException(400, "That truck belongs to a different vendor")
    if not t.get("vendor_id"):
        raise HTTPException(400, f"Truck {t.get('plate_number')} has no vendor - edit the truck and set its vendor first")
    return t

def _clean_truck(want_vid, raw):
    """Validate the truck carried by a driver/fleet account."""
    if raw in (0, "0", "", None):
        return None
    try:
        tid = int(raw)
    except (TypeError, ValueError):
        raise HTTPException(400, "truck_id must be a number")
    if LOCAL_MODE:
        t = next((x for x in _store["trucks"] if x["id"] == tid), None)
    else:
        t = db_1("SELECT id, vendor_id, is_active FROM trucks WHERE id=%s", (tid,))
    if not t or not t.get("is_active", 1):
        raise HTTPException(400, "Truck not found")
    if want_vid is not None and t.get("vendor_id") != want_vid:
        raise HTTPException(400, "That truck belongs to a different vendor")
    return tid

def get_driver(request):
    tok = (request.headers.get("X-Scan-Token") or "").strip()
    if not tok:
        raise HTTPException(401, "Sign in to the scanning app first")
    if LOCAL_MODE:
        s = _store["driver_sessions"].get(tok)
        if not s or str(s.get("expires_at") or "") <= nows():
            _store["driver_sessions"].pop(tok, None)
            raise HTTPException(401, "Your scanning session has expired - sign in again")
        d = next((x for x in _store["driver_accounts"] if x["id"] == s.get("driver_account_id")), None)
        d = row2d(d)
    else:
        s = db_1("SELECT * FROM driver_sessions WHERE token=%s", (tok,))
        if not s or str(s.get("expires_at") or "") <= nows():
            raise HTTPException(401, "Your scanning session has expired - sign in again")
        d = _driver_row(s.get("driver_account_id"))
    if not d or not d.get("is_active", 1):
        raise HTTPException(401, "This driver account is not active")
    return d

def _scan_actor(request):
    """Who performed a scan: the signed-in driver when there is one, else 'scanner'."""
    tok = (request.headers.get("X-Scan-Token") or "").strip()
    if tok:
        try:
            return get_driver(request).get("username") or "scanner"
        except HTTPException:
            pass
    return "scanner"

# --- Driver name on a request when the truck has none (V52) ----------------------
# A request's driver name comes from its Driver / Fleet account, which follows the truck
# (Fleet Management). When the truck has no driver name, the person signed in on the
# scanning app (their name and email) is saved on the requests when the pickup scan is
# ended, and the Masterlist shows that instead.
def _req_driver_name(r, account_name):
    n = str(account_name or "").strip()
    if n:
        return n
    pn = str((r or {}).get("pickup_driver_name") or "").strip()
    pe = str((r or {}).get("pickup_driver_email") or "").strip()
    if pn and pe and pn.lower() != pe.lower():
        return f"{pn} ({pe})"
    return pn or pe

def _trip_truck_driver_name(rows):
    tid = next((r.get("assigned_truck_id") for r in rows if r.get("assigned_truck_id")), None)
    if not tid:
        did = next((r.get("driver_account_id") for r in rows if r.get("driver_account_id")), None)
        tid = (_driver_row(did) or {}).get("truck_id") if did else None
    if not tid:
        return ""
    t = (next((x for x in _store["trucks"] if x["id"] == tid), None) if LOCAL_MODE
         else db_1("SELECT driver_name FROM trucks WHERE id=%s", (tid,)))
    return str((t or {}).get("driver_name") or "").strip()

def _pickup_driver_identity(request, rows):
    """(name, email) of who is signed in on the scanning app, only when the trip's truck
    has no driver name; None otherwise."""
    if _trip_truck_driver_name(rows):
        return None
    u = None
    try:
        u = _get_user_row(request)
    except Exception:
        u = None
    name = str((u or {}).get("name") or "").strip()
    email = str((u or {}).get("email") or "").strip()
    if not name and not email:
        name = _scan_actor(request)
        if name == "scanner":
            return None
    return name[:255], email[:255]

def _scan_row_names(r):
    if not LOCAL_MODE:
        return r
    r["account_name"] = next((a["name"] for a in _store["accounts"] if a["id"] == r.get("account_id")), "")
    r["origin_port_name"] = next((p["name"] for p in _store["ports"] if p["id"] == r.get("origin_port_id")), "")
    r["destination_port_name"] = next((p["name"] for p in _store["ports"] if p["id"] == r.get("destination_port_id")), "")
    r["department_name"] = next((d["name"] for d in _store["departments"] if d["id"] == r.get("department_id")), "")
    return r

# --- Where the driver was for each milestone ------------------------------------
# The scanning app sends the phone's location ({lat, lng, acc, addr} or {status} when
# location is off / refused) with each step. Whatever milestone a step records is
# stamped with it in truck_requests.milestone_geo, a JSON object
#   {"arrived_pickup_datetime": {"lat":..,"lng":..,"acc":..,"addr":"..","at":".."}, ...}
# The address comes from the phone (OpenStreetMap); when it is missing the server looks it
# up in the background (OpenStreetMap Nominatim, cached, at most one lookup a second).
_GEO = contextvars.ContextVar("scan_geo", default=None)
GEO_STATUSES = ("denied", "off", "unavailable", "timeout", "unsupported")
GEO_ADDR_MAX = 300
NOMINATIM_URL = os.environ.get("NOMINATIM_URL", "https://nominatim.openstreetmap.org/reverse")
GEO_USER_AGENT = os.environ.get("GEOCODE_USER_AGENT", "XB-Special-Projects-Truck-Booking/1.0")

def _clean_geo(g):
    """A location sent by the phone, checked; None when nothing usable was sent."""
    if not isinstance(g, dict):
        return None
    try:
        lat, lng = float(g.get("lat")), float(g.get("lng"))
    except (TypeError, ValueError):
        st = str(g.get("status") or "").strip().lower()
        return {"status": st} if st in GEO_STATUSES else None
    if not (-90 <= lat <= 90 and -180 <= lng <= 180) or (lat == 0 and lng == 0):
        return None
    out = {"lat": round(lat, 6), "lng": round(lng, 6)}
    try:
        acc = float(g.get("acc"))
        if 0 <= acc <= 100000:
            out["acc"] = round(acc)
    except (TypeError, ValueError):
        pass
    addr = re.sub(r"[\x00-\x1f<>]", " ", str(g.get("addr") or "")).strip()
    if addr:
        out["addr"] = re.sub(r"\s+", " ", addr)[:GEO_ADDR_MAX]
    return out

async def _geo_begin(request):
    """Read the phone's location from the request body for this step (None if absent)."""
    try:
        body = await request.json()
    except Exception:
        body = None
    g = _clean_geo(body.get("geo")) if isinstance(body, dict) else None
    _GEO.set(g)
    return g

def _geo_load(v):
    if isinstance(v, dict):
        return dict(v)
    try:
        d = json.loads(v) if v else {}
    except Exception:
        d = {}
    return d if isinstance(d, dict) else {}

def _geo_current(rid):
    if LOCAL_MODE:
        x = next((r for r in _store["truck_requests"] if r["id"] == rid), None)
        return _geo_load((x or {}).get("milestone_geo"))
    try:
        row = db_1("SELECT milestone_geo FROM truck_requests WHERE id=%s", (rid,))
    except Exception:
        return {}
    return _geo_load((row or {}).get("milestone_geo"))

_GEO_CACHE = {}
_GEO_LOCK = None

def _geo_lookup_addr(lat, lng):
    """Address for a point from OpenStreetMap Nominatim (cached; one call a second)."""
    import threading as _th
    import urllib.request as _ur
    global _GEO_LOCK
    k = (round(lat, 4), round(lng, 4))
    if k in _GEO_CACHE:
        return _GEO_CACHE[k]
    if _GEO_LOCK is None:
        _GEO_LOCK = _th.Lock()
    with _GEO_LOCK:
        if k in _GEO_CACHE:
            return _GEO_CACHE[k]
        url = f"{NOMINATIM_URL}?format=jsonv2&zoom=18&addressdetails=0&accept-language=en&lat={lat}&lon={lng}"
        addr = ""
        try:
            req = _ur.Request(url, headers={"User-Agent": GEO_USER_AGENT, "Accept": "application/json"})
            with _ur.urlopen(req, timeout=8) as r:
                addr = str((json.loads(r.read().decode("utf-8")) or {}).get("display_name") or "")[:GEO_ADDR_MAX]
        except Exception:
            addr = ""
        time.sleep(1.1)
        if addr:
            if len(_GEO_CACHE) > 5000:
                _GEO_CACHE.clear()
            _GEO_CACHE[k] = addr
        return addr

def _geo_fill_addr(rid, lat, lng):
    """Background: add the address to this request's milestones recorded at (lat, lng)."""
    try:
        addr = _geo_lookup_addr(lat, lng)
        if not addr:
            return
        cur = _geo_current(rid)
        hit = False
        for v in cur.values():
            if isinstance(v, dict) and not v.get("addr") and v.get("lat") == lat and v.get("lng") == lng:
                v["addr"] = addr
                hit = True
        if not hit:
            return
        js = json.dumps(cur, ensure_ascii=False)
        if LOCAL_MODE:
            for x in _store["truck_requests"]:
                if x["id"] == rid:
                    x["milestone_geo"] = js
        else:
            db_x("UPDATE truck_requests SET milestone_geo=%s WHERE id=%s", (js, rid))
    except Exception:
        pass

def _geo_stamp(row, values):
    """Add the step's location to `values` for every milestone this write records."""
    g = _GEO.get()
    if g is None or "milestone_geo" in values:
        return None
    new = [k for k in MILESTONE_FIELDS if values.get(k) and values.get(k) != row.get(k)]
    if not new:
        return None
    cur = _geo_current(row["id"])
    for k in new:
        cur[k] = dict(g, at=str(values[k]))
    values["milestone_geo"] = json.dumps(cur, ensure_ascii=False)
    return g if ("lat" in g and not g.get("addr")) else None

def _geo_out(items):
    """milestone_geo as an object on request rows sent to the browser."""
    for i in items or []:
        if isinstance(i, dict):
            i["milestone_geo"] = _geo_load(i.get("milestone_geo"))
    return items

def _write_fields(row, values, email=None):
    """Persist given truck_requests columns for one row, local + database."""
    values = dict(values)
    need_addr = _geo_stamp(row, values)
    _write_fields_raw(row, values, email)
    if need_addr and (not LOCAL_MODE or os.environ.get("GEOCODE_IN_LOCAL")):
        # After the write, so the background lookup finds the new location.
        try:
            import threading as _th
            _th.Thread(target=_geo_fill_addr, args=(row["id"], need_addr["lat"], need_addr["lng"]), daemon=True).start()
        except Exception:
            pass

_STATUS_SRC = contextvars.ContextVar("status_src", default=None)

def _log_status(rid, old, new, source, who):
    """One line of a request's Status history (who changed it, when and from where)."""
    try:
        old = int(old) if old not in (None, "") else None
        new = int(new)
    except (TypeError, ValueError):
        return
    if not rid or old == new:
        return
    rec = {"truck_request_id": rid, "old_status_id": old, "new_status_id": new,
           "source": (source or "")[:100] or None, "changed_by": (who or "")[:255] or None, "created_at": nows()}
    try:
        if LOCAL_MODE:
            _store.setdefault("request_status_log", []).append(dict(rec, id=nid("request_status_log")))
        else:
            db_i("""INSERT INTO request_status_log (truck_request_id,old_status_id,new_status_id,source,changed_by,created_at)
                VALUES (%s,%s,%s,%s,%s,%s)""", tuple(rec.values()))
    except Exception as e:   # the history must never block the change itself
        print(f"[status log] skipped: {e}")

def _status_history(rid):
    if LOCAL_MODE:
        rows = [row2d(x) for x in _store.get("request_status_log", []) if x.get("truck_request_id") == rid]
    else:
        try:
            rows = db_q("SELECT * FROM request_status_log WHERE truck_request_id=%s ORDER BY id", (rid,))
        except Exception:
            rows = []
    for r in rows:
        r["created_at"] = to_gmt8(r.get("created_at"))
    return sorted(rows, key=lambda x: x.get("id") or 0)

def _write_fields_raw(row, values, email=None):
    old_status = row.get("status_id")
    for k in values:
        if k not in SCAN_WRITABLE:
            raise HTTPException(500, "Unsupported field")
        row[k] = values[k]
    if "status_id" in values and values["status_id"] != old_status:
        _log_status(row.get("id"), old_status, values["status_id"],
                    _STATUS_SRC.get() or ("System repair" if str(email or "").startswith("system") else "Scanning app"), email)
    if LOCAL_MODE:
        for x in _store["truck_requests"]:
            if x["id"] == row["id"]:
                x.update(values)
                x["updated_at"] = nows()
                if email:
                    x["updated_by"] = email
                break
        return
    sets = [f"{k}=%s" for k in values]
    params = list(values.values())
    sets.append("updated_at=NOW()")
    if email:
        sets.append("updated_by=%s"); params.append(email)
    params.append(row["id"])
    db_x(f"UPDATE truck_requests SET {','.join(sets)} WHERE id=%s", tuple(params))

TRIP_EXEC_FIELDS = ("driver_account_id", "planned_driver_account_id", "late_reason", "unloading_remarks", "pickup_remarks",
                    "pickup_scan_key", "pickup_scan_closed_at", "unload_scan_key", "unload_scan_closed_at",
                    "pickup_driver_name", "pickup_driver_email", "pickup_manual_count", "unload_manual_count",
                    "unload_count_ref", "milestone_geo") + tuple(MILESTONE_FIELDS)

def _clear_trip_exec(rows, email=None):
    """Forget everything a driver did / was given on these requests (driver, scan links,
    milestones, scan counts, unloading scans) - used when requests leave their trip."""
    clears = {k: None for k in TRIP_EXEC_FIELDS}
    rids = []
    for r in rows:
        if not r or not r.get("id"):
            continue
        if any(r.get(k) for k in TRIP_EXEC_FIELDS) or LOCAL_MODE:
            _write_fields_raw(dict(r), clears, email)
        rids.append(r["id"])
    if not rids:
        return
    if LOCAL_MODE:
        _store["scan_unload"] = [s for s in _store["scan_unload"] if s.get("request_id") not in rids]
    else:
        db_x("DELETE FROM scan_unload_items WHERE request_id IN (%s)" % ",".join(["%s"] * len(rids)), tuple(rids))

def _set_milestones(rows, field, email=None):
    """Record `field` (auto-filling any earlier empty milestone with now).

    Refuses to run when a later milestone is already recorded on the row, so a
    out-of-order tap can never produce a backwards timeline.
    """
    idx = MILESTONE_FIELDS.index(field)
    earlier = MILESTONE_FIELDS[:idx]
    later = MILESTONE_FIELDS[idx + 1:]
    now = nows()
    for r in rows:
        hit = next((MILESTONE_LABEL[x] for x in later if r.get(x)), None)
        if hit:
            raise HTTPException(400, f"Cannot record {MILESTONE_LABEL[field]} - "
                                     f"{hit} is already recorded for {r.get('request_number') or r.get('id')}")
    applied = 0
    for r in rows:
        vals = {}
        for f in earlier + [field]:
            if not r.get(f):
                vals[f] = now
        if vals:
            _write_fields(r, vals, email)
            applied += 1
    return applied

def _manifest_ids_for(rid):
    if LOCAL_MODE:
        m = next((x for x in _store["manifests"] if x.get("truck_request_id") == rid), None)
        return list(m.get("ids") or []) if m else []
    m = db_1("SELECT ids_json FROM request_manifests WHERE truck_request_id=%s", (rid,))
    if not m:
        return []
    try:
        return json.loads(m.get("ids_json") or "[]")
    except Exception:
        return []

def _expected_pickup_ids(rows):
    out, seen = [], set()
    for r in rows:
        for x in _manifest_ids_for(r.get("id")):
            k = str(x).lower()
            if k in seen:
                continue
            seen.add(k)
            out.append(x)
    return out

def _trip_key_of(row):
    return trip_base(row.get("trip_id")) or f"req-{row.get('id')}"

def _scan_base(rows):
    for r in rows:
        b = trip_base(r.get("trip_id"))
        if b:
            return b
    return f"req-{rows[0].get('id')}"

def _rows_by_pickup_key(key):
    if not key:
        return []
    if LOCAL_MODE:
        return [_scan_row_names(row2d(r)) for r in _store["truck_requests"]
                if r.get("pickup_scan_key") == key]
    return db_q(_SCAN_SELECT + " WHERE tr.pickup_scan_key=%s", (key,))

def _rows_by_unload_key(key):
    if not key:
        return []
    if LOCAL_MODE:
        return [_scan_row_names(row2d(r)) for r in _store["truck_requests"]
                if r.get("unload_scan_key") == key]
    return db_q(_SCAN_SELECT + " WHERE tr.unload_scan_key=%s", (key,))

def _rows_for_base(base):
    """Every request that belongs to a trip, whatever its status."""
    if not base:
        return []
    if LOCAL_MODE:
        if base.startswith("req-"):
            try:
                rid = int(base[4:])
            except ValueError:
                return []
            return [_scan_row_names(row2d(r)) for r in _store["truck_requests"] if r["id"] == rid]
        return [_scan_row_names(row2d(r)) for r in _store["truck_requests"]
                if r.get("trip_id") and trip_base(r["trip_id"]) == base]
    if base.startswith("req-"):
        try:
            rid = int(base[4:])
        except ValueError:
            return []
        return db_q(_SCAN_SELECT + " WHERE tr.id=%s", (rid,))
    rows = db_q(_SCAN_SELECT + " WHERE tr.trip_id=%s OR tr.trip_id LIKE %s", (base, base + "-_"))
    return [r for r in rows if trip_base(r.get("trip_id")) == base]

def _pickup_scans(base, origin=None):
    """Pickup-scanned bags of a trip; with `origin`, only those scanned at that pickup stop
    (trips that pick up at several origin ports of one city)."""
    if not base:
        return []
    if LOCAL_MODE:
        out = [row2d(s) for s in _store["scan_pickup"] if s.get("trip_base") == base]
    else:
        out = db_q("SELECT * FROM scan_pickup_items WHERE trip_base=%s ORDER BY id", (base,))
    if origin is not None:
        out = [s for s in out if s.get("origin_port_id") == origin]
    return out

# --- Trips with several pickup stops ------------------------------------------------------
# Pending Allocation groups requests by origin port CITY, so one trip can pick up at several
# origin ports of the same city. Each origin port is a pickup stop with its own steps
# (Arrived at pickup, pickup scan, End Loading, Depart) and its own pickup scan link; the
# driver picks which stop to do next. A trip whose requests share one origin port works
# exactly as before (no stop choice, one pickup scan link).

def _trip_origins(rows):
    """Origin ports of the trip's live requests (not Cancelled / Foul Trip), in drop order."""
    base = _scan_base(rows) if rows else None
    trip = (_rows_for_base(base) if base and not str(base).startswith("req-") else None) or rows or []
    out = []
    for r in _ordered(trip):
        if r.get("status_id") in (5, 7) or not r.get("origin_port_id"):
            continue
        if r.get("origin_port_id") not in out:
            out.append(r.get("origin_port_id"))
    return out

def _pickup_scope(rows):
    """The pickup stop (origin port id) these rows are, on a trip with several pickup stops;
    None on a trip with one origin port."""
    if not rows:
        return None
    return rows[0].get("origin_port_id") if len(_trip_origins(rows)) > 1 else None

def _pickup_stop_rows(rows, origin):
    return [r for r in rows if origin is None or r.get("origin_port_id") == origin]

def _ensure_pickup_keys(rows, who="system"):
    """Each pickup stop of a multi-pickup trip has its own pickup scan link (one link per trip
    otherwise). Keys of stops that have started are never changed."""
    live = [r for r in rows if r.get("status_id") in (2, 3) and r.get("driver_account_id")]
    if not live:
        return False
    origins = _trip_origins(rows)
    multi = len(origins) > 1
    groups = {}
    for r in _ordered(live):
        groups.setdefault(r.get("origin_port_id") if multi else None, []).append(r)
    used, changed = set(), False
    started = lambda rs: any(x.get("arrived_pickup_datetime") or x.get("pickup_scan_closed_at") for x in rs)
    order = sorted(groups.items(), key=lambda kv: (not started(kv[1]), origins.index(kv[0]) if kv[0] in origins else 99))
    for _o, rs in order:
        # The stop keeps a key it already has, unless another stop took it first.
        want = next((x.get("pickup_scan_key") for x in rs
                     if x.get("pickup_scan_key") and x.get("pickup_scan_key") not in used), None) or secrets.token_hex(16)
        used.add(want)
        for x in rs:
            if x.get("pickup_scan_key") != want and not (started(rs) and x.get("pickup_scan_key")):
                _write_fields(x, {"pickup_scan_key": want}, who)
                x["pickup_scan_key"] = want
                changed = True
    return changed

def _unload_scans(rid):
    if LOCAL_MODE:
        return [row2d(s) for s in _store["scan_unload"] if s.get("request_id") == rid]
    return db_q("SELECT * FROM scan_unload_items WHERE request_id=%s ORDER BY id", (rid,))

def _scan_kind_of(scans, bag):
    k = str(bag).lower()
    for s in scans:
        if str(s.get("bag_id") or "").lower() == k:
            return s.get("scan_kind") or "original"
    return None

# --- Override bags (not on the manifest): approved or rejected by the office -------------
# The driver confirms each unknown bag on the pickup scan. Before the pickup scan can be
# ended, the trip's override bags are sent for approval (in-website alert / Google Chat to
# the roles ticked for "Override approval request"). An internal user approves or rejects
# them (with a reason). A decision covers exactly the bags it was asked for: if more are
# scanned afterwards, a new request is needed. Rejected bags are not accepted at unloading.
OV_REASON_MAX = 1000
OV_ALERT = "override_request"

def _ov_bags(base, origin=None):
    out, seen = [], set()
    for sc in _pickup_scans(base, origin):
        if (sc.get("scan_kind") or "original") == "override":
            b = str(sc.get("bag_id") or "")
            if b.lower() not in seen:
                seen.add(b.lower())
                out.append(b)
    return out

def _ov_reviews(base, key=None):
    """Approval requests of a trip, newest first; with `key`, only those of that pickup scan
    link (one pickup stop of a multi-pickup trip)."""
    if LOCAL_MODE:
        out = [dict(r) for r in reversed(_store.get("override_reviews", [])) if r.get("trip_base") == base]
    else:
        try:
            out = db_q("SELECT * FROM override_reviews WHERE trip_base=%s ORDER BY id DESC", (base,))
        except Exception:
            out = []
    if key:
        out = [r for r in out if r.get("pickup_scan_key") == key]
    return out

def _ov_review(rv_id):
    if LOCAL_MODE:
        return next((dict(r) for r in _store.get("override_reviews", []) if r.get("id") == rv_id), None)
    return db_1("SELECT * FROM override_reviews WHERE id=%s", (rv_id,))

def _ov_bag_list(rv):
    try:
        v = json.loads(rv.get("bags_json") or "[]")
    except Exception:
        v = []
    return [str(x) for x in v] if isinstance(v, list) else []

def _ov_pub(rv):
    if not rv:
        return None
    bags = _ov_bag_list(rv)
    return {"id": rv.get("id"), "trip_base": rv.get("trip_base"), "status": rv.get("status"),
            "bags": bags, "count": len(bags), "requested_by": rv.get("requested_by") or "",
            "requested_at": to_gmt8(rv.get("requested_at")),
            "decided_by_name": rv.get("decided_by_name") or "", "decided_by_email": rv.get("decided_by_email") or "",
            "decided_at": to_gmt8(rv.get("decided_at")), "reason": rv.get("reason") or ""}

def _ov_state(base, origin=None, key=None):
    """Override bags of a trip (or of one pickup stop: origin + its scan link key) and where
    their approval stands: none (no override bags) | needed (not asked yet) | pending |
    approved | rejected | stale (decided, but the bags changed since - ask again)."""
    bags = _ov_bags(base, origin) if base else []
    revs = _ov_reviews(base, key if origin is not None else None) if base else []
    rv = revs[0] if revs else None
    if not bags:
        return {"count": 0, "status": "none", "bags": [], "review": None}
    if not rv:
        status = "needed"
    elif {b.lower() for b in _ov_bag_list(rv)} == {b.lower() for b in bags}:
        status = rv.get("status") or "pending"
    else:
        status = "stale"
    return {"count": len(bags), "status": status, "bags": bags, "review": _ov_pub(rv)}

def _ov_rejected(base):
    """Bags (lower case) of the trip's latest decision when it was a rejection."""
    revs = _ov_reviews(base) if base else []
    # The latest decision of each pickup scan link counts (one link per pickup stop).
    out, seen_keys = set(), set()
    for rv in revs:
        k = rv.get("pickup_scan_key") or ""
        if k in seen_keys:
            continue
        seen_keys.add(k)
        if rv.get("status") == "rejected":
            out |= {b.lower() for b in _ov_bag_list(rv)}
    return out

def _ov_can_decide(u):
    role = str((u or {}).get("role") or "")
    if not role or is_vendor_role(role) or role in ("vendor", DRIVER_FLEET_ROLE, "new_user", "viewer"):
        return False   # Viewer is read-only: it may see the request but never decide it
    if role == "master_admin":
        return True
    try:
        return role in (_web_config()["roles"].get(OV_ALERT) or [])
    except Exception:
        return False

def _ov_create(base, key, bags, who):
    rec = {"trip_base": base, "pickup_scan_key": key, "bags_json": json.dumps(bags), "status": "pending",
           "requested_by": who, "requested_at": nows()}
    if LOCAL_MODE:
        lst = _store.setdefault("override_reviews", [])
        rec["id"] = (lst[-1]["id"] + 1) if lst else 1
        lst.append(rec)
        return rec["id"]
    return db_i("""INSERT INTO override_reviews (trip_base, pickup_scan_key, bags_json, status, requested_by, requested_at)
        VALUES (%s,%s,%s,%s,%s,%s)""", (base, key, rec["bags_json"], "pending", who, rec["requested_at"]))

def _ov_set_decision(rv_id, status, by_addr, by_name, reason):
    when = nows()
    if LOCAL_MODE:
        for r in _store.get("override_reviews", []):
            if r.get("id") == rv_id and r.get("status") == "pending":
                r.update({"status": status, "decided_by_email": by_addr, "decided_by_name": by_name,
                          "decided_at": when, "reason": reason or None})
        return
    db_x("""UPDATE override_reviews SET status=%s, decided_by_email=%s, decided_by_name=%s, decided_at=%s, reason=%s
        WHERE id=%s AND status='pending'""", (status, by_addr, by_name, when, reason or None, rv_id))

def _ov_note(base, rows=None):
    """Remark per override bag for the pickup scan manifest file (each pickup stop of a
    multi-pickup trip has its own approval)."""
    rows = rows or _rows_for_base(base) or []
    if len(_trip_origins(rows)) > 1:
        out = {}
        for o in _trip_origins(rows):
            st_rows = [r for r in rows if r.get("origin_port_id") == o]
            k = next((r.get("pickup_scan_key") for r in st_rows if r.get("pickup_scan_key")), None)
            out.update(_ov_note_of(_ov_state(base, o, k)))
        return out
    return _ov_note_of(_ov_state(base))

def _ov_note_of(st):
    rv = st.get("review") or {}
    who = rv.get("decided_by_name") or rv.get("decided_by_email") or ""
    if who and rv.get("decided_by_email") and rv.get("decided_by_email") != who:
        who = f"{who} ({rv.get('decided_by_email')})"
    if st["status"] == "approved":
        txt = "override - accepted" + (f" (approved by {who})" if who else "")
    elif st["status"] == "rejected":
        txt = "override - rejected" + (f" by {who}" if who else "") + (f": {rv.get('reason')}" if rv.get("reason") else "")
    elif st["status"] == "pending":
        txt = "override - waiting for approval"
    else:
        txt = "override - not approved yet"
    return {b.lower(): txt for b in st["bags"]}

def _record_scan(table, values, trip_base_val=None, rid=None, bag=None):
    """Insert one scan row; returns False when that bag is already recorded."""
    if LOCAL_MODE:
        rows = _store[table]
        for s in rows:
            same_bag = str(s.get("bag_id") or "").lower() == str(bag).lower()
            if table == "scan_pickup":
                if s.get("trip_base") == trip_base_val and same_bag:
                    return False
            elif s.get("request_id") == rid and same_bag:
                return False
        values = dict(values, id=nid(table))
        # The reader filters on these keys, so they must live on the row itself.
        if table == "scan_pickup":
            values["trip_base"] = trip_base_val
            values.setdefault("origin_port_id", None)
        values["request_id"] = rid
        values.setdefault("scanned_at", nows())
        rows.append(values)
        return True
    try:
        if table == "scan_pickup":
            try:
                db_i("""INSERT INTO scan_pickup_items (trip_base,request_id,bag_id,scan_kind,scanned_by,origin_port_id)
                    VALUES (%s,%s,%s,%s,%s,%s)""", (trip_base_val, rid, values["bag_id"],
                                                    values.get("scan_kind") or "original",
                                                    values.get("scanned_by"), values.get("origin_port_id")))
            except Exception as e:
                if "origin_port_id" not in str(e):
                    raise
                # V55 not applied yet: record the bag without its pickup stop.
                db_i("""INSERT INTO scan_pickup_items (trip_base,request_id,bag_id,scan_kind,scanned_by)
                    VALUES (%s,%s,%s,%s,%s)""", (trip_base_val, rid, values["bag_id"],
                                                 values.get("scan_kind") or "original",
                                                 values.get("scanned_by")))
        else:
            db_i("""INSERT INTO scan_unload_items (request_id,bag_id,scan_kind,scanned_by)
                VALUES (%s,%s,%s,%s)""", (rid, values["bag_id"],
                                          values.get("scan_kind") or "original",
                                          values.get("scanned_by")))
        return True
    except Exception:
        return False

def _unload_reference(row, trip_rows):
    """Bag ids an unloading scan at `row` accepts: the bags picked up for that drop.

    A pickup scan is tied to the drop whose manifest lists the bag. On a
    single-drop trip every pickup-scanned bag belongs to that one drop."""
    trip_rows = trip_rows or [row]
    base = _scan_base(trip_rows)
    single = len({r.get("id") for r in trip_rows}) <= 1
    rejected = _ov_rejected(base)
    out, seen = [], set()
    for s in _pickup_scans(base):
        rid = s.get("request_id")
        if rid == row.get("id") or (single and not rid):
            b = str(s.get("bag_id") or "")
            if (s.get("scan_kind") or "") == "override" and b.lower() in rejected:
                continue       # rejected by the office at pickup: not part of the load
            if b.lower() not in seen:
                seen.add(b.lower())
                out.append(b)
    return out

def _drop_no(row, trip_rows):
    """Drop # of a request inside its own trip (1..n, in drop order).

    drop_sequence counts across the whole truck, so a truck carrying two trips
    numbers the second trip 4, 5... The driver needs the number within the trip."""
    ordered = _ordered(trip_rows or [row])
    for i, r in enumerate(ordered):
        if r.get("id") == row.get("id"):
            return i + 1
    return row.get("drop_sequence")

def _drop_info(r, trip_rows=None):
    return {"request_id": r.get("id"), "request_number": r.get("request_number") or "",
            "account_name": r.get("account_name") or "",
            "destination_port_name": r.get("destination_port_name") or "",
            "drop_sequence": _drop_no(r, trip_rows) if trip_rows else r.get("drop_sequence")}

def _pickup_owner(bag, trip_rows):
    """The drop a bag was picked up for (None when not pickup-scanned or unattributed)."""
    base = _scan_base(trip_rows)
    k = str(bag).lower()
    hit = next((s for s in _pickup_scans(base) if str(s.get("bag_id") or "").lower() == k), None)
    if not hit:
        return None, False
    rid = hit.get("request_id")
    if not rid and len(trip_rows) == 1:
        rid = trip_rows[0].get("id")
    owner = next((r for r in trip_rows if r.get("id") == rid), None)
    return owner, True

MANUAL_COUNT_MAX = 100000

def _has_manifest(rid):
    if LOCAL_MODE:
        return any(m.get("truck_request_id") == rid for m in _store["manifests"])
    return bool(db_1("SELECT id FROM request_manifests WHERE truck_request_id=%s", (rid,)))

def _pickup_manual_ids(rows, scans=None):
    """Requests on the trip whose pickup bag count the driver may type in: no manifest
    uploaded and no bag scanned for them. A scanned bag that is tied to no request could
    belong to any request without a manifest, so it blocks them all."""
    if scans is None:
        scans = _pickup_scans(_scan_base(rows), _pickup_scope(rows))
    rejected = _ov_rejected(_scan_base(rows))
    # A bag tied to no request blocks typed counts - unless the office rejected it (override).
    loose = any(not s.get("request_id") and not ((s.get("scan_kind") or "") == "override"
                                                 and str(s.get("bag_id") or "").lower() in rejected) for s in scans)
    out = []
    for r in rows:
        if _has_manifest(r.get("id")):
            continue
        if loose or any(s.get("request_id") == r.get("id") for s in scans):
            continue
        out.append(r.get("id"))
    return out

def _unload_manual_ok(row, trip_rows):
    """The unloading bag count can be typed in when the request has no manifest, no bag was
    picked up for it by scan and no bag has been unload-scanned at it."""
    return (not _has_manifest(row.get("id")) and not _unload_scans(row.get("id"))
            and not _unload_reference(row, trip_rows))

def _unload_count_required(row, trip_rows):
    """Bags were pickup-scanned for this request but none has been unload-scanned: before
    the unloading scan can be ended the driver must type how many bags were unloaded."""
    return bool(_unload_reference(row, trip_rows)) and not _unload_scans(row.get("id"))

def _unload_count_allowed(row, trip_rows):
    return _unload_manual_ok(row, trip_rows) or _unload_count_required(row, trip_rows)

def _clean_count(v, label):
    try:
        n = int(str(v).strip())
    except (TypeError, ValueError):
        raise HTTPException(400, f"{label} must be a whole number")
    if n < 0 or n > MANUAL_COUNT_MAX:
        raise HTTPException(400, f"{label} must be between 0 and {MANUAL_COUNT_MAX}")
    return n

def _scan_summary(kind, rows, key, trip_rows=None):
    base = _scan_base(rows)
    closed_field = "pickup_scan_closed_at" if kind == "pickup" else "unload_scan_closed_at"
    closed = next((r.get(closed_field) for r in rows if r.get(closed_field)), None)
    scope = _pickup_scope(rows) if kind == "pickup" else None
    if kind == "pickup":
        scans = _pickup_scans(base, scope)      # one pickup stop of a multi-pickup trip: its own bags
        expected = _expected_pickup_ids(rows)
    else:
        # One unloading screen can cover a whole stop (several drops, same destination).
        if trip_rows is None:
            trip_rows = _rows_for_base(base) or rows
        scans, expected, seen = [], [], set()
        for x in rows:
            scans.extend(_unload_scans(x["id"]))
            for b in _unload_reference(x, trip_rows):
                if str(b).lower() not in seen:
                    seen.add(str(b).lower())
                    expected.append(b)
    exp_set = {str(x).lower() for x in expected}
    scanned = []
    for s in scans:
        b = str(s.get("bag_id") or "")
        scanned.append({"bag_id": b, "scan_kind": s.get("scan_kind") or "original",
                        "request_id": s.get("request_id"),
                        "scanned_at": to_gmt8(s.get("scanned_at")),
                        "known": (b.lower() in exp_set) if exp_set else None})
    scanned_keys = {x["bag_id"].lower() for x in scanned}
    original = sum(1 for x in scanned if x["scan_kind"] != "override")
    override = sum(1 for x in scanned if x["scan_kind"] == "override")
    remaining = len(exp_set - scanned_keys)
    extra = {}
    if kind == "pickup":
        started = any(r.get("arrived_pickup_datetime") for r in rows)
        mode = "manifest" if exp_set else "free"
        manual_ids = set(_pickup_manual_ids(rows, scans))
        extra["manual_count_ids"] = sorted(manual_ids)
        extra["override_review"] = _ov_state(base, scope, key)
        if scope is not None:
            extra["pickup_stop"] = {"origin_port_id": scope,
                                    "origin_port_name": rows[0].get("origin_port_name") or "",
                                    "stops": len(_trip_origins(rows))}
    else:
        started = all(x.get("arrived_dest_datetime") for x in rows)
        mode = "pickup"
        extra["manual_ok"] = len(rows) == 1 and _unload_count_allowed(rows[0], trip_rows)
        extra["manual_required"] = len(rows) == 1 and _unload_count_required(rows[0], trip_rows)
        extra["pickup_scanned_count"] = len(_unload_reference(rows[0], trip_rows))
        extra["pickup_manual_count"] = rows[0].get("pickup_manual_count")
        extra["unload_manual_count"] = rows[0].get("unload_manual_count")
        extra["stop_size"] = len(rows)
        extra["manual_requests"] = [{"id": x.get("id"), "request_number": x.get("request_number"),
                                     "drop_sequence": _drop_no(x, trip_rows),
                                     "account_name": x.get("account_name") or "",
                                     "pickup_manual_count": x.get("pickup_manual_count"),
                                     "unload_manual_count": x.get("unload_manual_count"),
                                     "required": _unload_count_required(x, trip_rows),
                                     "pickup_scanned_count": len(_unload_reference(x, trip_rows))}
                                    for x in rows if _unload_count_allowed(x, trip_rows)]
    usage = _att_usage([r.get("id") for r in rows])
    return {**extra, "kind": kind, "trip_id": base, "key": key,
            "mode": mode,
            "attach_max_bytes": ATTACH_MAX_BYTES,
            "pickup_remarks": next((r.get("pickup_remarks") for r in rows if r.get("pickup_remarks")), None) if kind == "pickup" else None,
            "expected_count": (len(exp_set) if (exp_set or kind == "unload") else None),
            "scanned_count": len(scans),
            "original_count": original,
            "override_count": override,
            "remaining_count": remaining,
            "scanned": scanned,
            "started": started,
            "closed": bool(closed), "closed_at": to_gmt8(closed),
            # Only this driver account (signed in on the scanning app) may end the scan.
            "driver_account_id": next((r.get("driver_account_id") for r in rows if r.get("driver_account_id")), None),
            "requests": [{"id": r.get("id"), "request_number": r.get("request_number"),
                          "drop_sequence": _drop_no(r, trip_rows or rows),
                          "account_name": r.get("account_name") or "",
                          "destination_port_name": r.get("destination_port_name") or "",
                          "pickup_manual_count": r.get("pickup_manual_count"),
                          "att_bytes": usage.get(r.get("id"), (0, 0))[0],
                          "att_count": usage.get(r.get("id"), (0, 0))[1],
                          "status_id": r.get("status_id")} for r in rows]}

def _att_usage(ids):
    """{request id: (bytes, files)} of the requests' attachments."""
    ids = [int(i) for i in ids if i]
    if not ids:
        return {}
    out = {}
    if LOCAL_MODE:
        for a in _store["attachments"]:
            rid = a.get("truck_request_id")
            if rid in ids:
                b, n = out.get(rid, (0, 0))
                out[rid] = (b + int(a.get("file_size") or 0), n + 1)
        return out
    for row in db_q("SELECT truck_request_id AS rid, COALESCE(SUM(file_size),0) AS b, COUNT(*) AS n "
                    "FROM truck_request_attachments WHERE truck_request_id IN %s GROUP BY truck_request_id", (ids,)):
        out[int(row["rid"])] = (int(row["b"] or 0), int(row["n"] or 0))
    return out

SCAN_CSV_HEADER = ["Bag ID", "Trip ID", "International MAWB", "Domestic MAWB", "Account",
                   "Origin", "Destination", "Drop #", "Remark"]

def _scan_lines(rows, scans, expected, placed=None, notes=None):
    """One line per bag of a scan session: the bag, its trip, the MAWBs, account,
    origin, destination and drop of the request it belongs to, and how it was scanned
    (original / override / missing).

    `placed` maps bag id (lower case) -> request for override bags that are on no
    manifest but were later unloaded at a drop: they take that drop's Trip ID and
    details (e.g. 11E-00087-A). Override bags not unloaded anywhere yet show the
    trip's own ID (e.g. 11E-00087)."""
    by_id = {r.get("id"): r for r in rows}
    base = _scan_base(rows) if rows else ""
    placed = placed or {}

    def line(bag, owner, remark):
        o = owner or {}
        return [str(bag), str(o.get("trip_id") or base), str(o.get("international_mawb") or ""),
                str(o.get("domestic_mawb") or ""), str(o.get("account_name") or ""),
                str(o.get("origin_port_name") or ""), str(o.get("destination_port_name") or ""),
                o.get("drop_sequence") or "", remark]

    out, seen = [], set()
    for x in expected:
        k = str(x).lower()
        if k in seen:
            continue
        seen.add(k)
        owner = None
        for r in rows:
            if k in {str(m).lower() for m in _manifest_ids_for(r.get("id"))}:
                owner = r
                break
        if owner is None and len(rows) == 1:
            owner = rows[0]
        kind = _scan_kind_of(scans, x)
        out.append(line(x, owner, kind if kind else "missing"))
    for sc in scans:
        b = str(sc.get("bag_id") or "")
        if b.lower() in seen:
            continue
        seen.add(b.lower())
        owner = by_id.get(sc.get("request_id")) or placed.get(b.lower()) or (rows[0] if len(rows) == 1 else None)
        kind = sc.get("scan_kind") or "original"
        out.append(line(b, owner, (notes or {}).get(b.lower(), kind) if kind == "override" else kind))
    return out

def _scan_xlsx_bytes(lines) -> bytes:
    """The scan manifest as Excel with every ID / Trip ID stored as text, so Excel shows
    long numeric bag IDs in full and never reads 11E-00087 as the number 1.1E-86."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter
    wb = Workbook()
    ws = wb.active
    ws.title = "Scan manifest"
    ws.append(SCAN_CSV_HEADER)
    for c in range(1, len(SCAN_CSV_HEADER) + 1):
        cell = ws.cell(row=1, column=c)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1E40AF")
    text_cols = {1, 2, 3, 4}   # Bag ID, Trip ID, MAWBs
    for i, ln in enumerate(lines, start=2):
        for c, v in enumerate(ln, start=1):
            cell = ws.cell(row=i, column=c, value=v)
            if c in text_cols:
                cell.data_type = "s"
                cell.number_format = "@"
    for c, w in enumerate((30, 16, 20, 18, 18, 16, 18, 8, 10), start=1):
        ws.column_dimensions[get_column_letter(c)].width = w
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(SCAN_CSV_HEADER))}{max(1, len(lines) + 1)}"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()

def _scan_csv(rows, scans, expected, label, fmt="xlsx", placed=None, notes=None):
    lines = _scan_lines(rows, scans, expected, placed, notes)
    if fmt == "csv":
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(SCAN_CSV_HEADER)
        w.writerows(lines)
        return Response(("\ufeff" + buf.getvalue()).encode("utf-8"), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{label}-scan.csv"'})
    return Response(_scan_xlsx_bytes(lines),
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{label}-scan.xlsx"'})

# --- Driver / Fleet account management ------------------------------------

def _trip_stage(rows):
    """Plain-language progress of one trip, from its requests' milestones."""
    rows = _ordered(rows)
    total = len(rows)
    done = sum(1 for r in rows if r.get("status_id") == 4)
    active = [r for r in rows if r.get("status_id") in (2, 3)]
    if not active:
        return "Completed", "done"
    if any(r.get("status_id") == 3 for r in active):
        cur = active[0]
        d = rows.index(cur) + 1
        if cur.get("unload_scan_closed_at"):
            return f"Drop {d}: unloading scan ended ({done}/{total} delivered)", "transit"
        if cur.get("start_unloading_datetime"):
            return f"Drop {d}: unloading ({done}/{total} delivered)", "transit"
        if cur.get("arrived_dest_datetime"):
            return f"Drop {d}: arrived at destination ({done}/{total} delivered)", "transit"
        return f"In Transit to drop {d} ({done}/{total} delivered)", "transit"
    if any(r.get("end_loading_datetime") for r in active):
        return "Loaded - waiting to depart", "loading"
    if any(r.get("pickup_scan_closed_at") for r in active):
        return "Pickup scan ended - waiting for End Loading", "loading"
    if any(r.get("start_loading_datetime") for r in active):
        return "Loading (pickup scan in progress)", "loading"
    if any(r.get("arrived_pickup_datetime") for r in active):
        return "Arrived at pickup", "loading"
    return "Allocated - not started", "allocated"

def _driver_trip_map(driver_ids):
    """driver id -> [{trip_id, status, stage, drops}] for trips still open."""
    if not driver_ids:
        return {}
    if LOCAL_MODE:
        mine = [_scan_row_names(row2d(r)) for r in _store["truck_requests"]
                if r.get("driver_account_id") in driver_ids and r.get("status_id") in (2, 3)]
    else:
        marks = ",".join(["%s"] * len(driver_ids))
        mine = db_q(_SCAN_SELECT + f" WHERE tr.driver_account_id IN ({marks}) AND tr.status_id IN (2,3)",
                    tuple(driver_ids))
    by = {}
    for r in mine:
        by.setdefault(r.get("driver_account_id"), {}).setdefault(_trip_key_of(r), []).append(r)
    out = {}
    for did, trips in by.items():
        lst = []
        for base, rs in trips.items():
            full = _rows_for_base(base) or rs
            label, tone = _trip_stage(full)
            fcs = [to_gmt8(r.get("final_call_datetime")) for r in rs if r.get("final_call_datetime")]
            lst.append({"trip_id": base,
                        "status_id": 3 if any(r.get("status_id") == 3 for r in rs) else 2,
                        "status_name": "In Transit" if any(r.get("status_id") == 3 for r in rs) else "Allocated",
                        "stage": label, "tone": tone, "drops": len(full),
                        "final_call_datetime": min(fcs) if fcs else None})
        lst.sort(key=lambda t: str(t.get("final_call_datetime") or "9999-12-31"))
        out[did] = lst
    return out

@app.get("/api/driver-accounts")
def list_driver_accounts(request: Request):
    require_page_unlock(request, FLEET_PAGE)
    u, vid = require_vendor_or_admin(request)
    _sync_driver_contacts()
    rows = _driver_rows(vid)
    trips = _driver_trip_map([d.get("id") for d in rows])
    out = []
    for d in rows:
        p = _driver_public(d)
        p["trips"] = trips.get(d.get("id"), [])
        out.append(p)
    return out

@app.post("/api/driver-accounts")
async def create_driver_account(request: Request):
    require_page_unlock(request, FLEET_PAGE)
    u, vid = require_vendor_or_admin(request)
    body = await request.json()
    username = _clean_username(body.get("username"))
    password = str(body.get("password") or "")
    if len(password) < 4:
        raise HTTPException(400, "Password must be at least 4 characters")
    # The truck comes first: its plate # decides the account's vendor, driver name and phone.
    truck = _account_truck(vid, body.get("truck_id"))
    if _driver_by_username(username):
        raise HTTPException(400, "That username is already in use")
    taken = _truck_account(truck["id"])
    if taken:
        raise HTTPException(400, f"Truck {truck.get('plate_number')} already has a Driver / Fleet account "
                                 f"({taken.get('username')}) - only one account per truck plate #")
    want_vid, tid = truck.get("vendor_id"), truck["id"]
    # Override codes are no longer used (bags not on the manifest are approved by the office).
    ov_hash = ov_salt = None
    hashed, salt = _pw_new(password)
    vals = (want_vid, username, hashed, salt,
            str(truck.get("driver_name") or "").strip() or None,
            str(truck.get("driver_phone") or "").strip() or None,
            1 if body.get("is_active", True) else 0, tid)
    if LOCAL_MODE:
        d = {"id": nid("driver_accounts"), "vendor_id": vals[0], "username": vals[1],
             "password_hash": vals[2], "password_salt": vals[3], "driver_name": vals[4],
             "driver_phone": vals[5], "is_active": bool(vals[6]), "truck_id": vals[7],
             "override_hash": ov_hash, "override_salt": ov_salt,
             "active_trip_id": None, "created_at": nows(), "updated_at": nows()}
        _store["driver_accounts"].append(d)
        _sync_driver_contacts()
        return _driver_public(_driver_row(d["id"]))
    did = db_i("""INSERT INTO driver_accounts (vendor_id,username,password_hash,password_salt,
        driver_name,driver_phone,is_active,truck_id,override_hash,override_salt)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""", vals + (ov_hash, ov_salt))
    _sync_driver_contacts()
    return _driver_public(_driver_row(did))

@app.put("/api/driver-accounts/{did}")
async def update_driver_account(did: int, request: Request):
    require_page_unlock(request, FLEET_PAGE)
    u, vid = require_vendor_or_admin(request)
    d = _driver_row(did)
    if not d:
        raise HTTPException(404, "Driver account not found")
    _driver_vendor_ok(vid, d.get("vendor_id"))
    body = await request.json()
    sets, params = [], []
    if "username" in body:
        username = _clean_username(body.get("username"))
        other = _driver_by_username(username)
        if other and other.get("id") != did:
            raise HTTPException(400, "That username is already in use")
        sets.append("username=%s"); params.append(username)
    if str(body.get("password") or ""):
        password = str(body.get("password"))
        if len(password) < 4:
            raise HTTPException(400, "Password must be at least 4 characters")
        hashed, salt = _pw_new(password)
        sets.extend(["password_hash=%s", "password_salt=%s"]); params.extend([hashed, salt])
    # Driver name, phone and vendor are not typed here: they follow the truck (see below).
    if "is_active" in body:
        active = 1 if body.get("is_active") else 0
        sets.append("is_active=%s"); params.append(active)
        if not active and LOCAL_MODE:
            for t, s in list(_store["driver_sessions"].items()):
                if s.get("driver_account_id") == did:
                    _store["driver_sessions"].pop(t, None)
    if "truck_id" in body:
        truck = _account_truck(vid, body.get("truck_id"))
        taken = _truck_account(truck["id"], other_than=did)
        if taken:
            raise HTTPException(400, f"Truck {truck.get('plate_number')} already has a Driver / Fleet account "
                                     f"({taken.get('username')}) - only one account per truck plate #")
        sets.append("truck_id=%s"); params.append(truck["id"])
        sets.append("vendor_id=%s"); params.append(truck.get("vendor_id"))
    if not sets:
        raise HTTPException(400, "Nothing to update")
    if LOCAL_MODE:
        for x in _store["driver_accounts"]:
            if x["id"] == did:
                for i, k in enumerate([s.split("=")[0] for s in sets]):
                    x[k] = params[i]
                if not x.get("is_active", 1):
                    for t, s in list(_store["driver_sessions"].items()):
                        if s.get("driver_account_id") == did:
                            _store["driver_sessions"].pop(t, None)
                x["updated_at"] = nows()
                _sync_driver_contacts()
                return _driver_public(_driver_row(did))
        raise HTTPException(404, "Driver account not found")
    params.append(did)
    db_x(f"UPDATE driver_accounts SET {','.join(sets)},updated_at=NOW() WHERE id=%s", tuple(params))
    _sync_driver_contacts()
    return _driver_public(_driver_row(did))

@app.delete("/api/driver-accounts/{did}")
async def delete_driver_account(did: int, request: Request):
    require_page_unlock(request, FLEET_PAGE)
    u, vid = require_vendor_or_admin(request)
    d = _driver_row(did)
    if not d:
        raise HTTPException(404, "Driver account not found")
    _driver_vendor_ok(vid, d.get("vendor_id"))
    if LOCAL_MODE:
        _store["driver_accounts"] = [x for x in _store["driver_accounts"] if x["id"] != did]
        for t, s in list(_store["driver_sessions"].items()):
            if s.get("driver_account_id") == did:
                _store["driver_sessions"].pop(t, None)
        for r in _store["truck_requests"]:
            if r.get("driver_account_id") == did:
                r["driver_account_id"] = None
        return {"ok": True}
    db_x("UPDATE truck_requests SET driver_account_id=NULL WHERE driver_account_id=%s", (did,))
    db_x("DELETE FROM driver_sessions WHERE driver_account_id=%s", (did,))
    db_x("DELETE FROM driver_accounts WHERE id=%s", (did,))
    return {"ok": True}

# --- Scanning app authentication ------------------------------------------

@app.post("/api/scan/login")
async def scan_login(request: Request):
    body = await request.json()
    username = str(body.get("username") or "").strip()
    password = str(body.get("password") or "")
    if not username or not password:
        raise HTTPException(400, "Username and password are required")
    d = _driver_by_username(username)
    if not d or not _pw_ok(password, d.get("password_hash"), d.get("password_salt")):
        raise HTTPException(401, "Wrong username or password")
    if not d.get("is_active", 1):
        raise HTTPException(403, "This driver account is not active")
    tok = secrets.token_hex(32)
    exp = (datetime.now(_GMT8) + timedelta(days=SCAN_SESSION_DAYS)).strftime("%Y-%m-%d %H:%M:%S")
    if LOCAL_MODE:
        _store["driver_sessions"][tok] = {"driver_account_id": d["id"],
                                          "created_at": nows(), "expires_at": exp}
    else:
        db_x("INSERT INTO driver_sessions (token,driver_account_id,expires_at) VALUES (%s,%s,%s)",
             (tok, d["id"], exp))
    return {"token": tok, "driver": _driver_public(d), "role_upgraded": _upgrade_new_user_to_driver(request)}

def _upgrade_new_user_to_driver(request: Request):
    """A signed-in New User (no access) who signs in to the scanning app with a valid
    driver / fleet account becomes Driver/Fleet straight away - no Master Admin needed.
    Only New User is ever changed; a failed sign-in never reaches here."""
    if not request.headers.get("X-Forwarded-Email"):
        return False
    try:
        u = _get_user_row(request)
        if not u or u.get("role") != "new_user":
            return False
        if LOCAL_MODE:
            for x in _store["users"]:
                if x["id"] == u["id"] and x.get("role") == "new_user":
                    x["role"] = DRIVER_FLEET_ROLE; x["updated_at"] = nows()
            return True
        db_x("UPDATE users SET role=%s WHERE id=%s AND role='new_user'", (DRIVER_FLEET_ROLE, u["id"]))
        return True
    except Exception as e:
        print(f"NEW USER -> DRIVER/FLEET UPGRADE FAILED: {e}")
        return False

@app.post("/api/scan/logout")
async def scan_logout(request: Request):
    tok = (request.headers.get("X-Scan-Token") or "").strip()
    if tok:
        if LOCAL_MODE:
            _store["driver_sessions"].pop(tok, None)
        else:
            db_x("DELETE FROM driver_sessions WHERE token=%s", (tok,))
    return {"ok": True}

@app.get("/api/scan/me")
def scan_me(request: Request):
    return _driver_public(get_driver(request))

# --- Driver trip flow ------------------------------------------------------

def _driver_trip_rows(driver, base):
    if LOCAL_MODE:
        rows = [_scan_row_names(row2d(r)) for r in _store["truck_requests"]
                if r.get("driver_account_id") == driver.get("id")
                and r.get("status_id") in (2, 3) and _trip_key_of(r) == base]
    else:
        rows = db_q(_SCAN_SELECT + " WHERE tr.driver_account_id=%s AND tr.status_id IN (2,3)",
                    (driver.get("id"),))
        rows = [r for r in rows if _trip_key_of(r) == base]
    if not rows:
        raise HTTPException(404, "This trip is not assigned to your account")
    for r in rows:
        if not _owned_by_vendor(r, driver.get("vendor_id")):
            raise HTTPException(403, "This trip belongs to another vendor")
    return rows

def _ordered(rows):
    return sorted(rows, key=lambda x: (x.get("drop_sequence") is None,
                                       x.get("drop_sequence") or 0, x.get("id")))

def _trip_started(rows):
    """A trip is in progress once the driver has tapped Arrived at pickup."""
    return any(r.get("arrived_pickup_datetime") for r in rows)

def _trip_detail(driver, rows):
    base = _scan_base(rows)
    all_rows = _rows_for_base(base) or rows
    expected = _expected_pickup_ids(all_rows)
    scans = _pickup_scans(base)
    pk = next((r.get("pickup_scan_key") for r in rows if r.get("pickup_scan_key")), None)
    closed = next((r.get("pickup_scan_closed_at") for r in rows if r.get("pickup_scan_closed_at")), None)
    reqs = []
    stop_lead, stop_size, lead_stop = {}, {}, set()
    for si, st in enumerate(_stops(rows)):
        for x in st:
            stop_lead[x.get("id")] = st[0].get("id")
            stop_size[x.get("id")] = len(st)
            if si == 0:
                lead_stop.add(x.get("id"))
    for i, r in enumerate(_ordered(rows)):
        usc = _unload_scans(r.get("id"))
        uref = _unload_reference(r, all_rows)
        uk = r.get("unload_scan_key")
        reqs.append({
            "id": r.get("id"), "request_number": r.get("request_number"),
            "drop_sequence": r.get("drop_sequence"), "drop_no": _drop_no(r, all_rows),
            "status_id": r.get("status_id"),
            "account_name": r.get("account_name") or "",
            # Shown on My trips so the driver can tell trips apart before starting one.
            "department_name": r.get("department_name") or "",
            "international_mawb": r.get("international_mawb") or "",
            "domestic_mawb": r.get("domestic_mawb") or "",
            "fid": r.get("fid") or "",
            "final_call_datetime": to_gmt8(r.get("final_call_datetime")),
            "origin_port_name": r.get("origin_port_name") or "",
            "origin_port_id": r.get("origin_port_id"),
            "destination_port_name": r.get("destination_port_name") or "",
            "quantity": r.get("quantity"), "weight_kg": r.get("weight_kg"),
            "volume_cbm": r.get("volume_cbm"),
            "manifest_id_count": len(_manifest_ids_for(r.get("id"))),
            "arrived_pickup_datetime": to_gmt8(r.get("arrived_pickup_datetime")),
            "start_loading_datetime": to_gmt8(r.get("start_loading_datetime")),
            "end_loading_datetime": to_gmt8(r.get("end_loading_datetime")),
            "arrived_dest_datetime": to_gmt8(r.get("arrived_dest_datetime")),
            "start_unloading_datetime": to_gmt8(r.get("start_unloading_datetime")),
            "end_unloading_datetime": to_gmt8(r.get("end_unloading_datetime")),
            "late_reason": r.get("late_reason"),
            "unloading_remarks": r.get("unloading_remarks"),
            "pickup_remarks": r.get("pickup_remarks"),
            "pickup_scan_key": r.get("pickup_scan_key"),
            "unload_scan_key": uk,
            "unload_scan_closed": bool(r.get("unload_scan_closed_at")),
            "unload_scan_count": len(usc),
            "unload_expected_count": len(uref),
            "is_next_drop": r.get("id") in lead_stop,
            "stop_lead_id": stop_lead.get(r.get("id")),
            "stop_size": stop_size.get(r.get("id"), 1),
            "destination_port_id": r.get("destination_port_id"),
            "pickup_manual_count": r.get("pickup_manual_count"),
            "unload_manual_count": r.get("unload_manual_count"),
            "attachments": _scan_att_list(r.get("id"), driver),
        })
    # Pickup stops (one per origin port) of a trip that picks up at several ports of one city.
    origins = _trip_origins(all_rows)
    pickups, cur_pickup, focus = [], None, None
    if len(origins) > 1:
        cur_pickup = _current_pickup(rows)
        for o in origins:
            st = [r for r in _ordered(rows) if r.get("origin_port_id") == o]
            if not st:
                continue
            sk = next((r.get("pickup_scan_key") for r in st if r.get("pickup_scan_key")), None)
            sexp = _expected_pickup_ids(st)
            sclosed = next((r.get("pickup_scan_closed_at") for r in st if r.get("pickup_scan_closed_at")), None)
            pickups.append({
                "origin_port_id": o, "origin_port_name": st[0].get("origin_port_name") or "",
                "key": sk, "request_ids": [r.get("id") for r in st],
                "request_numbers": [r.get("request_number") for r in st],
                "arrived": bool(any(r.get("arrived_pickup_datetime") for r in st)),
                "arrived_at": to_gmt8(next((r.get("arrived_pickup_datetime") for r in st if r.get("arrived_pickup_datetime")), None)),
                "end_loading": all(r.get("end_loading_datetime") for r in st),
                "departed": all(r.get("status_id") == 3 for r in st),
                "current": o == cur_pickup,
                "mode": "manifest" if sexp else "free",
                "expected_count": (len(sexp) if sexp else None),
                "scanned_count": len(_pickup_scans(base, o)),
                "closed": bool(sclosed), "closed_at": to_gmt8(sclosed),
                "remarks": next((r.get("pickup_remarks") for r in st if r.get("pickup_remarks")), None)})
        # The single "pickup" block shows the stop in progress (else the next one to do).
        focus = next((p for p in pickups if p["current"]), None) or next((p for p in pickups if not p["departed"]), None) \
            or (pickups[-1] if pickups else None)
        if focus:
            frows = [r for r in rows if r.get("origin_port_id") == focus["origin_port_id"]]
            pk = focus["key"]
            closed = next((r.get("pickup_scan_closed_at") for r in frows if r.get("pickup_scan_closed_at")), None)
            expected = _expected_pickup_ids(frows)
            scans = _pickup_scans(base, focus["origin_port_id"])
    fcs = [to_gmt8(r.get("final_call_datetime")) for r in rows if r.get("final_call_datetime")]
    return {"trip_id": base, "status_id": 3 if any(r.get("status_id") == 3 for r in rows) else 2,
            "multi_pickup": len(pickups) > 1,
            "pickups": pickups,
            "current_pickup": cur_pickup,
            "all_departed": all(r.get("status_id") == 3 for r in rows),
            "final_call_datetime": min(fcs) if fcs else None,
            "driver": _driver_public(driver),
            "in_progress": _trip_started(rows),
            "total_drops": len(all_rows),
            "delivered_drops": sum(1 for r in all_rows if r.get("status_id") == 4),
            "pickup": {"key": pk,
                       "mode": "manifest" if expected else "free",
                       "expected_count": (len(expected) if expected else None),
                       "scanned_count": len(scans),
                       "closed": bool(closed), "closed_at": to_gmt8(closed),
                       "origin_port_id": (focus or {}).get("origin_port_id") if pickups else None,
                       "origin_port_name": (focus or {}).get("origin_port_name") if pickups else None,
                       "remarks": (focus or {}).get("remarks") if pickups else
                       next((r.get("pickup_remarks") for r in all_rows if r.get("pickup_remarks")), None)},
            "requests": reqs}

def _driver_active_rows(driver):
    if LOCAL_MODE:
        rows = [_scan_row_names(row2d(r)) for r in _store["truck_requests"]
                if r.get("driver_account_id") == driver.get("id")
                and r.get("status_id") in (2, 3)]
    else:
        rows = db_q(_SCAN_SELECT + " WHERE tr.driver_account_id=%s AND tr.status_id IN (2,3)",
                    (driver.get("id"),))
    # Only trips of the driver's own vendor (the trip steps refuse the others anyway).
    return [r for r in rows if _owned_by_vendor(r, driver.get("vendor_id"))]

def _busy_trip(driver, except_base=None):
    """The trip this driver has started but not finished, other than except_base."""
    groups = {}
    for r in _driver_active_rows(driver):
        groups.setdefault(_trip_key_of(r), []).append(r)
    for b, rs in groups.items():
        if b != except_base and _trip_started(rs):
            return b
    return None

def _set_active_trip(driver, base):
    if LOCAL_MODE:
        for d in _store["driver_accounts"]:
            if d["id"] == driver.get("id"):
                d["active_trip_id"] = base
        return
    db_x("UPDATE driver_accounts SET active_trip_id=%s,updated_at=NOW() WHERE id=%s",
         (base, driver.get("id")))

@app.get("/api/scan/trips")
def scan_trips(request: Request):
    driver = get_driver(request)
    rows = _driver_active_rows(driver)
    groups = {}
    for r in rows:
        groups.setdefault(_trip_key_of(r), []).append(r)
    out = [_trip_detail(driver, rs) for rs in groups.values()]
    out.sort(key=lambda g: (not g.get("in_progress"), str(g.get("final_call_datetime") or "9999-12-31")))
    busy = next((g["trip_id"] for g in out if g.get("in_progress")), None)
    for g in out:
        g["locked"] = bool(busy) and g["trip_id"] != busy
        g["locked_by"] = busy if g["locked"] else None
    return out

def _origin_name(rows, origin):
    return next((r.get("origin_port_name") for r in rows if r.get("origin_port_id") == origin and r.get("origin_port_name")), "") or "this pickup"

def _current_pickup(rows):
    """Multi-pickup trip: the pickup stop the driver has arrived at but not left yet."""
    for o in _trip_origins(rows):
        st = [r for r in rows if r.get("origin_port_id") == o and r.get("status_id") == 2]
        if st and any(r.get("arrived_pickup_datetime") for r in st):
            return o
    return None

def _pickup_stop_for(rows, body, arriving=False):
    """The requests a pickup step (Arrived at pickup / End Loading / Depart) applies to.
    One origin port: the whole trip, as before. Several (same city): the stop the driver
    chose (origin_port_id) for Arrived at pickup, else the stop in progress."""
    origins = _trip_origins(rows)
    if len(origins) <= 1:
        return rows, None
    want = (body or {}).get("origin_port_id")
    try:
        want = int(want) if want not in (None, "") else None
    except (TypeError, ValueError):
        raise HTTPException(400, "Invalid pickup")
    if want is not None and want not in origins:
        raise HTTPException(400, "That pickup is not on this trip")
    cur = _current_pickup(rows)
    if arriving:
        if cur is not None and cur != want:
            raise HTTPException(409, f"Finish the pickup at {_origin_name(rows, cur)} (End Loading and Depart) before arriving at another pickup")
        if want is None:
            raise HTTPException(400, {"code": "choose_pickup",
                                      "detail": "This trip picks up at several origin ports - choose which pickup you are arriving at"})
        stop = [r for r in rows if r.get("origin_port_id") == want and r.get("status_id") == 2]
        if not stop:
            raise HTTPException(409, f"The pickup at {_origin_name(rows, want)} is already done")
        return stop, want
    o = want if want is not None else cur
    if o is None:
        raise HTTPException(400, "Complete Step 1 (Arrived at pickup) first")
    return [r for r in rows if r.get("origin_port_id") == o], o

@app.post("/api/scan/trips/{base}/pickup-arrival")
async def scan_pickup_arrival(base: str, request: Request):
    driver = get_driver(request)
    body = await request.json() or {}
    await _geo_begin(request)
    rows = _driver_trip_rows(driver, base)
    if all(r.get("status_id") != 2 for r in rows):
        raise HTTPException(400, "This trip has already left")
    stop, origin = _pickup_stop_for(rows, body, arriving=True)
    first_pickup = not _trip_started(rows)
    if _trip_started(stop):
        raise HTTPException(409, "Arrived at pickup is already recorded for this trip" if origin is None else
                            f"Arrived at pickup is already recorded for {_origin_name(rows, origin)}")
    busy = _busy_trip(driver, except_base=_scan_base(rows))
    if busy:
        raise HTTPException(409, f"Finish trip {busy} (every step up to the last drop) before starting another trip")
    fcs = [to_gmt8(r.get("final_call_datetime")) for r in rows if r.get("final_call_datetime")]
    fc = min(fcs) if fcs else None
    late = str(body.get("late_reason") or "").strip()
    if late:
        late = late[:LATE_REASON_MAX]
    # The Final Call is the trip's first pickup: a late reason is asked only there.
    if first_pickup and fc and nows() > fc and not late:
        raise HTTPException(409, {"code": "late_required",
                                  "detail": "This trip is past its Final Call time - record why the arrival is late",
                                  "final_call": fc})
    _ensure_pickup_keys(_rows_for_base(_scan_base(rows)) or rows, driver.get("username"))
    _set_milestones([r for r in stop if r.get("status_id") == 2], "arrived_pickup_datetime",
                    driver.get("username"))
    if late:
        for r in rows:
            _write_fields(r, {"late_reason": late}, driver.get("username"))
    _set_active_trip(driver, _scan_base(rows))
    return _trip_detail(driver, [r for r in _driver_trip_rows(driver, base)])

@app.post("/api/scan/trips/{base}/end-loading")
async def scan_end_loading(base: str, request: Request):
    driver = get_driver(request)
    try:
        body = await request.json() or {}
    except Exception:
        body = {}
    await _geo_begin(request)
    rows = [r for r in _driver_trip_rows(driver, base) if r.get("status_id") == 2]
    if not rows:
        raise HTTPException(400, "This trip has already left")
    rows, _o = _pickup_stop_for(rows, body if isinstance(body, dict) else {})
    if not rows:
        raise HTTPException(400, "This pickup has already left")
    if not _trip_started(rows):
        raise HTTPException(400, "Complete Step 1 (Arrived at pickup) first")
    if not any(r.get("pickup_scan_closed_at") for r in rows):
        raise HTTPException(400, "Complete Step 2 (end the pickup scan) before End Loading")
    if all(r.get("end_loading_datetime") for r in rows):
        raise HTTPException(409, "End Loading is already recorded for this trip")
    _set_milestones(rows, "end_loading_datetime", driver.get("username"))
    return _trip_detail(driver, _driver_trip_rows(driver, base))

PICKUP_MILESTONES = ("arrived_pickup_datetime", "start_loading_datetime", "end_loading_datetime")

def _dtk(v):
    return str(v or "").replace("T", " ")[:19]

def _heal_pickup_times(rows, base, who):
    """Arrived pickup / Start / End loading happen once per trip and are written on every
    request of it. A request that lost one (e.g. a Masterlist edit saved from an old screen) or
    had one typed later than its own arrival at the destination takes the trip's recorded time
    again, so the driver is never stuck (11ELEVEN-00174 could not Depart; CORE-00147 could not
    finish its last drop). Returns how many requests were corrected."""
    trip = _rows_for_base(base) or rows
    multi = len(_trip_origins(trip)) > 1
    fixed = 0
    for r in rows:
        vals = {}
        # Several pickup stops: each stop has its own pickup times.
        peers = [x for x in trip if not multi or x.get("origin_port_id") == r.get("origin_port_id")]
        for f in PICKUP_MILESTONES:
            known = sorted(_dtk(x.get(f)) for x in peers if x.get(f) and x.get("id") != r.get("id"))
            if not known:
                continue
            ref = known[0]
            cur = _dtk(r.get(f))
            arr = _dtk(r.get("arrived_dest_datetime"))
            if not cur or (arr and cur > arr and ref <= arr):
                vals[f] = ref
        if vals:
            _write_fields(r, vals, who)
            fixed += 1
    return fixed

@app.post("/api/scan/trips/{base}/depart")
async def scan_depart(base: str, request: Request):
    driver = get_driver(request)
    try:
        body = await request.json() or {}
    except Exception:
        body = {}
    rows = [r for r in _driver_trip_rows(driver, base) if r.get("status_id") == 2]
    if not rows:
        raise HTTPException(400, "This trip has already left")
    rows, _o = _pickup_stop_for(rows, body if isinstance(body, dict) else {})
    if not rows:
        raise HTTPException(400, "This pickup has already left")
    if any(r.get("end_loading_datetime") for r in rows):
        # End Loading was tapped for the trip: requests that lost the time get it back.
        _heal_pickup_times(rows, base, driver.get("username"))
    missing = [r for r in rows if not r.get("end_loading_datetime")]
    if missing:
        raise HTTPException(400, "Complete Step 3 (End Loading) before setting off")
    _STATUS_SRC.set("Scanning app: Depart")
    for r in rows:
        _write_fields(r, {"status_id": 3}, driver.get("username"))
    alert_trip("departed", _scan_base(rows))
    return _trip_detail(driver, _driver_trip_rows(driver, base))

@app.post("/api/scan/requests/{rid}/drop-arrival")
async def scan_drop_arrival(rid: int, request: Request):
    driver = get_driver(request)
    await _geo_begin(request)
    rows = _driver_trip_rows(driver, _trip_key_of(_scan_request_or_404(rid, driver)))
    target = next((r for r in rows if r.get("id") == rid), None)
    if not target:
        raise HTTPException(404, "This request is not on your trip")
    if target.get("status_id") not in (2, 3):
        raise HTTPException(400, "This drop is already finished")
    _check_drop_turn(rows, target)
    stop = [x for x in _stop_of(rows, target) if not x.get("arrived_dest_datetime")]
    if not stop:
        raise HTTPException(409, "Arrived at destination is already recorded for this drop")
    # Same destination, back to back: one tap records the arrival for every drop of the stop.
    _set_milestones(stop, "arrived_dest_datetime", driver.get("username"))
    return _trip_detail(driver, _driver_trip_rows(driver, _trip_key_of(target)))

@app.post("/api/scan/requests/{rid}/start-unload")
async def scan_start_unload(rid: int, request: Request):
    driver = get_driver(request)
    rows = _driver_trip_rows(driver, _trip_key_of(_scan_request_or_404(rid, driver)))
    target = next((r for r in rows if r.get("id") == rid), None)
    if not target:
        raise HTTPException(404, "This request is not on your trip")
    if target.get("status_id") not in (2, 3):
        raise HTTPException(400, "This drop is already finished")
    if target.get("unload_scan_closed_at"):
        raise HTTPException(409, "Unloading has already been completed for this drop")
    _check_drop_turn(rows, target)
    if not target.get("arrived_dest_datetime"):
        raise HTTPException(400, "Tap Arrived at destination for this drop first")
    # Start Unloading is no longer stamped here: the first bag accepted by the
    # unloading scan records it. This only makes sure the scan link exists (one per
    # request; a stop's unloading screen is opened with its first request's link).
    for x in _stop_of(rows, target):
        if not x.get("unload_scan_key"):
            _write_fields(x, {"unload_scan_key": secrets.token_hex(16)}, driver.get("username"))
    return _trip_detail(driver, _driver_trip_rows(driver, _trip_key_of(target)))

@app.post("/api/scan/requests/{rid}/finish")
async def scan_finish(rid: int, request: Request):
    driver = get_driver(request)
    await _geo_begin(request)
    base_row = _scan_request_or_404(rid, driver)
    rows = _driver_trip_rows(driver, _trip_key_of(base_row))
    target = next((r for r in rows if r.get("id") == rid), None)
    if not target:
        raise HTTPException(404, "This request is not on your trip")
    if target.get("status_id") == 4:
        return {"ok": True, "status_id": 4}
    if target.get("status_id") not in (2, 3):
        raise HTTPException(400, "This drop is already finished")
    _check_drop_turn(rows, target)
    # Every open drop of the stop is finished together - also one that already carries an
    # End Unloading time (e.g. typed on the Masterlist) but is not Delivered yet. Skipping
    # those left CORE-00147 with a drop that could never be finished.
    stop = list(_stop_of(rows, target))
    if _heal_pickup_times(stop, _trip_key_of(target), driver.get("username")):
        rows = _driver_trip_rows(driver, _trip_key_of(base_row))
        ids = {x.get("id") for x in stop}
        stop = [x for x in rows if x.get("id") in ids]
    for x in stop:
        if not x.get("arrived_dest_datetime"):
            raise HTTPException(400, "Tap Arrived at destination for this drop first")
        if not x.get("unload_scan_closed_at"):
            raise HTTPException(400, "End the unloading scan for this drop before finishing it")
    try:
        req_body = await request.json()
    except Exception:
        req_body = {}
    remarks = str((req_body or {}).get("unloading_remarks") or "").strip() if isinstance(req_body, dict) else ""
    if len(remarks) > UNLOADING_REMARKS_MAX:
        raise HTTPException(400, f"POD / DO remarks can be at most {UNLOADING_REMARKS_MAX} characters")
    now = nows()
    # Check every drop of the stop first, then finish them all (one tap for the stop).
    plan = []
    for x in stop:
        # An End Unloading time already recorded for the drop is kept - unless it does not fit
        # the drop's timeline (e.g. typed without seconds, just before the arrival); then the
        # time of this tap is used, as for any other drop.
        err = None
        for end_at in ([_dtk(x.get("end_unloading_datetime")), now] if x.get("end_unloading_datetime") else [now]):
            vals = {"end_unloading_datetime": end_at, "status_id": 4}
            if remarks:
                vals["unloading_remarks"] = remarks
            if not x.get("start_unloading_datetime"):
                # Nothing was scanned at this drop, so no bag stamped Start Unloading.
                vals["start_unloading_datetime"] = end_at
            body = {f: x.get(f) for f in MILESTONE_FIELDS}
            body.update({k: v for k, v in vals.items() if k in MILESTONE_FIELDS})
            try:
                validate_delivered_chronology(body)
                err = None
                break
            except HTTPException as e:
                err = e
        if err is not None:
            raise HTTPException(400, f"{x.get('request_number') or 'This drop'}: {err.detail}. "
                                     "Ask the operations team to correct the times on the Masterlist, then tap Finish again.")
        plan.append((x, vals))
    _STATUS_SRC.set("Scanning app: Finish drop")
    for x, vals in plan:
        _write_fields(x, vals, driver.get("username"))
        _finalize_delivered(x, driver.get("username"))
        alert_request("delivered", x.get("id"), _alert_before(x))
    done_ids = {x.get("id") for x, _v in plan}
    left = [r for r in rows if r.get("id") not in done_ids]
    if not left:
        _set_active_trip(driver, None)
    return {"ok": True, "status_id": 4, "trip_complete": not left, "finished": len(done_ids)}

def _stops(rows):
    """Open drops grouped into stops: drops next to each other (in drop order) that go to
    the same destination port are one stop, done with one set of steps a - d."""
    out = []
    for r in _ordered(rows):
        if out and out[-1][0].get("destination_port_id") and \
                out[-1][0].get("destination_port_id") == r.get("destination_port_id"):
            out[-1].append(r)
        else:
            out.append([r])
    return out

def _stop_of(rows, target):
    for st in _stops(rows):
        if any(x.get("id") == target.get("id") for x in st):
            return st
    return [target]

def _check_drop_turn(rows, target):
    """Drops are worked strictly in drop # order, and only after Depart. Drops of the
    current stop (same destination, back to back) are worked together."""
    if target.get("status_id") != 3:
        raise HTTPException(400, "Complete Step 4 (Depart) before working on the drops")
    left = [r for r in rows if r.get("status_id") == 2]
    if left:
        # Multi-pickup trip: every pickup stop is done (Depart) before the first drop.
        names = ", ".join(dict.fromkeys(r.get("origin_port_name") or "" for r in left if r.get("origin_port_name")))
        raise HTTPException(400, "Finish every pickup first" + (f" ({names} still to pick up)" if names else "") + " - then the drops")
    stops = _stops(rows) if rows else []
    first = stops[0][0] if stops else None
    if first and not any(x.get("id") == target.get("id") for x in stops[0]):
        full = _rows_for_base(_scan_base(rows)) or rows
        raise HTTPException(400, f"Finish drop {_drop_no(first, full)} ({first.get('request_number') or ''}) first - drops are done in order")

def _scan_request_or_404(rid, driver):
    if LOCAL_MODE:
        row = next((x for x in _store["truck_requests"] if x["id"] == rid), None)
        row = row2d(row)
    else:
        row = db_1("SELECT * FROM truck_requests WHERE id=%s", (rid,))
    if not row:
        raise HTTPException(404, "Request not found")
    if row.get("driver_account_id") != driver.get("id"):
        raise HTTPException(404, "This request is not assigned to your account")
    if not _owned_by_vendor(row, driver.get("vendor_id")):
        raise HTTPException(404, "Request not found")
    return row

def _finalize_delivered(row, email):
    """The bookkeeping update_request does when a request becomes Delivered."""
    if LOCAL_MODE:
        for r in _store["truck_requests"]:
            if r["id"] == row["id"]:
                if not r.get("actual_cost"):
                    r["actual_cost"] = r.get("estimated_cost", 0)
                tid = r.get("assigned_truck_id")
                if tid:
                    peers = [x for x in _store["truck_requests"] if x.get("assigned_truck_id") == tid]
                    _ensure_trip_id_before_terminal(r, peers)
                    archive_truck_requests(tid, email)
                    remaining = [x for x in _store["truck_requests"]
                                 if x.get("assigned_truck_id") == tid and x.get("status_id") not in (4, 5, 7)]
                    if not remaining:
                        for t in _store["trucks"]:
                            if t["id"] == tid:
                                t["status"] = "available"; break
                    else:
                        recalculate_trip_rates(tid)
                break
        return
    db_x("UPDATE truck_requests SET actual_cost=estimated_cost WHERE id=%s AND actual_cost=0", (row["id"],))
    tid = row.get("assigned_truck_id")
    if not tid:
        return
    cur = db_1("""SELECT id, request_number, status_id, drop_sequence, trip_id,
        account_id, assigned_truck_id FROM truck_requests WHERE id=%s""", (row["id"],))
    if cur and not cur.get("trip_id"):
        peers = db_q("""SELECT id, request_number, status_id, drop_sequence, trip_id,
            account_id, assigned_truck_id FROM truck_requests WHERE assigned_truck_id=%s""", (tid,))
        _ensure_trip_id_before_terminal(cur, peers)
        if cur.get("trip_id"):
            db_x("UPDATE truck_requests SET trip_id=%s WHERE id=%s AND trip_id IS NULL",
                 (cur["trip_id"], row["id"]))
    archive_truck_requests(tid, email)
    remaining = db_1("SELECT COUNT(*) as c FROM truck_requests WHERE assigned_truck_id=%s AND status_id NOT IN (4,5,7)", (tid,))
    if remaining and remaining.get("c", 0) == 0:
        db_x("UPDATE trucks SET status='available' WHERE id=%s", (tid,))
    else:
        recalculate_trip_rates(tid)

# --- The public scan links (QR / barcode) ---------------------------------

@app.get("/api/scan/pickup/{key}")
def scan_pickup_get(key: str, ov: Optional[str] = None):
    rows = _rows_by_pickup_key(key)
    if not rows:
        raise HTTPException(404, "This scan link is not valid any more")
    return _scan_summary("pickup", rows, key)

@app.post("/api/scan/pickup/{key}")
async def scan_pickup_post(key: str, request: Request):
    body = await request.json() or {}
    await _geo_begin(request)
    rows = _rows_by_pickup_key(key)
    if not rows:
        raise HTTPException(404, "This scan link is not valid any more")
    bag = str(body.get("bag_id") or "").strip()
    if not bag:
        raise HTTPException(400, "No bag ID was read")
    if len(bag) > 255:
        raise HTTPException(400, "Bag ID is too long")
    if any(r.get("pickup_scan_closed_at") for r in rows):
        raise HTTPException(409, "Pickup scanning has been closed for this trip")
    if not any(r.get("arrived_pickup_datetime") for r in rows):
        raise HTTPException(409, "Step 1 first: the driver must tap Arrived at pickup before bags can be scanned")
    base = _scan_base(rows)
    expected = _expected_pickup_ids(rows)
    exp_set = {str(x).lower() for x in expected}
    actor = _scan_actor(request)
    kind = "original"
    if exp_set and bag.lower() not in exp_set:
        # Already scanned (e.g. forced through earlier)? That is a duplicate, not unknown.
        if _scan_kind_of(_pickup_scans(base), bag):
            return {"result": "duplicate", "bag_id": bag,
                    "detail": "Bag ID already scanned on this trip",
                    **_scan_summary("pickup", rows, key)}
        # Not on any manifest: recorded only after the driver confirms it. Every such
        # (override) bag needs the office's approval before the pickup scan can be ended.
        if not body.get("confirm_unknown"):
            return {"result": "unknown", "bag_id": bag, "needs_confirm": True,
                    "detail": "Bag ID is not on this trip manifest",
                    **_scan_summary("pickup", rows, key)}
        kind = "override"
    owner = next((r for r in rows
                  if str(bag).lower() in {str(m).lower() for m in _manifest_ids_for(r.get("id"))}), None)
    if owner is None and len(rows) == 1:
        owner = rows[0]
    ok = _record_scan("scan_pickup",
                      {"bag_id": bag, "scan_kind": kind, "scanned_by": actor,
                       "origin_port_id": _pickup_scope(rows)},     # the pickup stop (multi-pickup trips)
                      trip_base_val=base, rid=(owner or {}).get("id"), bag=bag)
    if not ok:
        return {"result": "duplicate", "bag_id": bag,
                "detail": "Bag ID already scanned on this trip",
                **_scan_summary("pickup", rows, key)}
    for r in rows:
        if not r.get("start_loading_datetime"):
            _set_milestones([r], "start_loading_datetime", actor)
    return {"result": "success", "bag_id": bag, "scan_kind": kind,
            "request_id": (owner or {}).get("id"),
            "drop": _drop_info(owner, rows) if owner else None,
            **_scan_summary("pickup", rows, key)}

@app.post("/api/scan/pickup/{key}/remove")
async def scan_pickup_remove(key: str, request: Request):
    """Remove a bag from the pickup scan (X on Last scans), only while the pickup scan is still
    open: on a trip without a manifest any bag (any bag ID is accepted, so a wrong scan is
    recorded); on a trip with a manifest only an override bag (not on the manifest) - its office
    approval then follows the bags that are left. Anyone with the scan link may remove, as
    anyone with it may scan."""
    try:
        body = await request.json() or {}
    except Exception:
        body = {}
    rows = _rows_by_pickup_key(key)
    if not rows:
        raise HTTPException(404, "This scan link is not valid any more")
    if any(r.get("pickup_scan_closed_at") for r in rows):
        raise HTTPException(409, "Pickup scanning has been closed for this trip")
    has_manifest = bool(_expected_pickup_ids(rows))
    bag = str((body or {}).get("bag_id") or "").strip() if isinstance(body, dict) else ""
    if not bag:
        raise HTTPException(400, "No bag ID given")
    base = _scan_base(rows)
    if has_manifest and bag.lower() in {str(x).lower() for x in _expected_pickup_ids(rows)}:
        raise HTTPException(400, "This bag is on the manifest - only override bags (not on the manifest) can be removed")
    hit = next((s for s in _pickup_scans(base, _pickup_scope(rows)) if str(s.get("bag_id") or "").lower() == bag.lower()), None)
    if not hit:
        raise HTTPException(404, "That bag is not on the scan list")
    if has_manifest and hit.get("scan_kind") != "override":
        raise HTTPException(400, "This bag is on the manifest - only override bags (not on the manifest) can be removed")
    if LOCAL_MODE:
        _store["scan_pickup"] = [s for s in _store["scan_pickup"]
                                 if not (s.get("trip_base") == base and str(s.get("bag_id") or "").lower() == bag.lower())]
    else:
        db_x("DELETE FROM scan_pickup_items WHERE trip_base=%s AND LOWER(bag_id)=LOWER(%s)", (base, bag))
    return {"result": "removed", "bag_id": hit.get("bag_id"), **_scan_summary("pickup", rows, key)}

PICKUP_REMARKS_MAX = 1000

def _clean_pickup_remarks(v):
    t = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", str(v or "")).strip()
    if len(t) > PICKUP_REMARKS_MAX:
        raise HTTPException(400, f"Pickup remarks can be at most {PICKUP_REMARKS_MAX} characters")
    return t

@app.post("/api/scan/pickup/{key}/remarks")
async def scan_pickup_remarks(key: str, request: Request):
    """Pickup remarks typed by the driver on the pickup scan page: saved on every request
    of the trip. They can be changed until the pickup scan is ended."""
    driver = get_driver(request)
    try:
        body = await request.json() or {}
    except Exception:
        body = {}
    rows = _rows_by_pickup_key(key)
    if not rows:
        raise HTTPException(404, "This scan link is not valid any more")
    if not any(r.get("driver_account_id") == driver.get("id") for r in rows):
        raise HTTPException(403, "This trip is not yours")
    if any(r.get("pickup_scan_closed_at") for r in rows):
        raise HTTPException(409, "The pickup scan has ended - remarks can no longer be changed")
    rem = _clean_pickup_remarks(body.get("pickup_remarks") if isinstance(body, dict) else "")
    for r in rows:
        if r.get("status_id") in (2, 3):
            _write_fields(r, {"pickup_remarks": rem or None}, driver.get("username"))
    return {"ok": True, "pickup_remarks": rem or None}

@app.post("/api/scan/pickup/{key}/override-request")
async def scan_override_request(key: str, request: Request):
    """The driver ends the pickup scan with bags not on the manifest: ask the office to
    approve or reject them. Returns where the approval stands (asking twice is harmless)."""
    driver = get_driver(request)
    rows = _rows_by_pickup_key(key)
    if not rows:
        raise HTTPException(404, "This scan link is not valid any more")
    if not any(r.get("driver_account_id") == driver.get("id") for r in rows):
        raise HTTPException(403, "This trip is not yours")
    if any(r.get("pickup_scan_closed_at") for r in rows):
        raise HTTPException(409, "The pickup scan has already ended")
    base = _scan_base(rows)
    scope = _pickup_scope(rows)
    st = _ov_state(base, scope, key)
    if not st["count"]:
        return st
    if st["status"] in ("needed", "stale"):
        rv_id = _ov_create(base, key, st["bags"], driver.get("username") or "driver")
        alert_override(base, rv_id)
        st = _ov_state(base, scope, key)
    return st

def _ov_state_of_review(rv):
    """Approval state of the pickup stop an approval request belongs to."""
    base = rv.get("trip_base")
    rows = _rows_for_base(base) or []
    key = rv.get("pickup_scan_key")
    st_rows = [r for r in rows if key and r.get("pickup_scan_key") == key]
    scope = _pickup_scope(st_rows) if st_rows else None
    return _ov_state(base, scope, key) if scope is not None else _ov_state(base)

def _ov_detail(rv, u):
    out = _ov_pub(rv)
    rows = _rows_for_base(rv.get("trip_base")) or []
    lead = _ordered(rows)[0] if rows else {}
    d = _driver_public(_driver_row(lead.get("driver_account_id"))) if lead.get("driver_account_id") else None
    out.update({"trip_id": _trip_label(rv.get("trip_base"), rows) if rows else rv.get("trip_base"),
                "request_numbers": [r.get("request_number") for r in _ordered(rows)],
                "request_id": lead.get("id"), "driver": d,
                "vendor_name": _alert_vendor_name(lead) if lead else "",
                "is_current": ((_ov_state_of_review(rv).get("review") or {}).get("id") == rv.get("id")),
                "can_decide": _ov_can_decide(u) and rv.get("status") == "pending"})
    return out

@app.get("/api/override-reviews/{rv_id}")
def get_override_review(rv_id: int, request: Request):
    """One override approval request (internal users)."""
    u = get_user(request)
    role = str(u.get("role") or "")
    if is_vendor_role(role) or role in ("vendor", DRIVER_FLEET_ROLE, "new_user"):
        raise HTTPException(403, "Internal users only")
    rv = _ov_review(rv_id)
    if not rv:
        raise HTTPException(404, "Approval request not found")
    return _ov_detail(rv, u)

@app.post("/api/override-reviews/{rv_id}/decide")
async def decide_override_review(rv_id: int, request: Request):
    """Approve or reject the override bags of a pickup scan (roles ticked for the
    Override approval request alert, and Master Admin). Rejecting needs a reason."""
    u = get_user(request)
    if not _ov_can_decide(u):
        raise HTTPException(403, "Your role cannot approve or reject override bags")
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    decision = str(body.get("decision") or "").strip().lower()
    if decision not in ("approve", "reject"):
        raise HTTPException(400, "decision must be approve or reject")
    reason = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", str(body.get("reason") or "")).strip()
    if decision == "reject" and not reason:
        raise HTTPException(400, "Type the reason for rejecting")
    if len(reason) > OV_REASON_MAX:
        raise HTTPException(400, f"The reason can be at most {OV_REASON_MAX} characters")
    rv = _ov_review(rv_id)
    if not rv:
        raise HTTPException(404, "Approval request not found")
    if rv.get("status") != "pending":
        raise HTTPException(409, "This request was already " + str(rv.get("status")) +
                            (f" by {rv.get('decided_by_name') or rv.get('decided_by_email')}" if rv.get("decided_by_email") else ""))
    _ov_set_decision(rv_id, "approved" if decision == "approve" else "rejected",
                     u.get("email") or "", u.get("name") or u.get("email") or "", reason if decision == "reject" else "")
    return _ov_detail(_ov_review(rv_id), u)

@app.post("/api/scan/pickup/{key}/end")
async def scan_pickup_end(key: str, request: Request):
    body = await request.json() or {}
    await _geo_begin(request)
    rows = _rows_by_pickup_key(key)
    if not rows:
        raise HTTPException(404, "This scan link is not valid any more")
    if not _may_close(request, body, key, rows):
        raise HTTPException(403, "Only the trip's driver, signed in on the scanning app, can end the pickup scan")
    if any(r.get("pickup_scan_closed_at") for r in rows):
        return _scan_summary("pickup", rows, key)
    ovs = _ov_state(_scan_base(rows), _pickup_scope(rows), key)
    if ovs["count"] and ovs["status"] not in ("approved", "rejected"):
        raise HTTPException(409, {"code": "override_pending",
                                  "detail": f"{ovs['count']} bag(s) not on the manifest are waiting for the office's approval"
                                  if ovs["status"] == "pending" else
                                  f"{ovs['count']} bag(s) not on the manifest need the office's approval first",
                                  "override_review": ovs})
    # Bag counts typed by the driver for requests with no manifest and no bag scanned.
    counts = body.get("manual_counts") or {}
    if not isinstance(counts, dict):
        raise HTTPException(400, "manual_counts must be an object")
    allowed = set(_pickup_manual_ids(rows))
    by_id = {r.get("id"): r for r in rows}
    clean = {}
    for k, v in counts.items():
        if v is None or str(v).strip() == "":
            continue
        try:
            rid = int(k)
        except (TypeError, ValueError):
            raise HTTPException(400, "Unknown request in manual_counts")
        if rid not in by_id:
            raise HTTPException(400, "That request is not on this trip")
        if rid not in allowed:
            raise HTTPException(400, f"{by_id[rid].get('request_number') or rid} has a manifest or scanned bags - its bag count comes from the scans")
        clean[rid] = _clean_count(v, f"Bag count for {by_id[rid].get('request_number') or rid}")
    now = nows()
    actor = _scan_actor(request)
    rem = _clean_pickup_remarks(body.get("pickup_remarks")) if "pickup_remarks" in body else None
    who = _pickup_driver_identity(request, rows)
    for r in rows:
        vals = {"pickup_scan_closed_at": now}
        if who:
            vals["pickup_driver_name"], vals["pickup_driver_email"] = who[0] or None, who[1] or None
        if rem is not None:
            vals["pickup_remarks"] = rem or None
        if r.get("id") in clean:
            vals["pickup_manual_count"] = clean[r.get("id")]
            # No manifest and no bag scanned: Start Loading is when the driver confirms
            # the bag count (End Loading still comes from the End Loading button).
            vals["start_loading_datetime"] = now
            if not r.get("arrived_pickup_datetime"):
                # Like every other milestone: an earlier empty one is filled too.
                vals["arrived_pickup_datetime"] = now
        _write_fields(r, vals, actor if r.get("id") in clean else None)
    return _scan_summary("pickup", _rows_by_pickup_key(key) or rows, key)

def _unload_stop(key_rows):
    """The requests one unloading screen covers: the request of the scan link plus the
    other open drops of the same stop (same destination, back to back) in the same state."""
    row = key_rows[0]
    trip_rows = _rows_for_base(_scan_base(key_rows)) or key_rows
    same = [r for r in trip_rows if r.get("status_id") in (2, 3)
            and bool(r.get("unload_scan_closed_at")) == bool(row.get("unload_scan_closed_at"))]
    if not any(r.get("id") == row.get("id") for r in same):
        return [row], trip_rows
    stop = _stop_of(same, row)
    # The scan link's own request comes first (photos / overrides attach to it).
    stop = [next(r for r in stop if r.get("id") == row.get("id"))] + [r for r in stop if r.get("id") != row.get("id")]
    return stop, trip_rows

@app.get("/api/scan/unload/{key}")
def scan_unload_get(key: str, ov: Optional[str] = None):
    rows = _rows_by_unload_key(key)
    if not rows:
        raise HTTPException(404, "This scan link is not valid any more")
    stop, trip_rows = _unload_stop(rows)
    return _scan_summary("unload", stop, key, trip_rows)

@app.post("/api/scan/unload/{key}")
async def scan_unload_post(key: str, request: Request):
    body = await request.json() or {}
    await _geo_begin(request)
    rows = _rows_by_unload_key(key)
    if not rows:
        raise HTTPException(404, "This scan link is not valid any more")
    stop, trip_rows = _unload_stop(rows)
    row = stop[0]
    bag = str(body.get("bag_id") or "").strip()
    if not bag:
        raise HTTPException(400, "No bag ID was read")
    if len(bag) > 255:
        raise HTTPException(400, "Bag ID is too long")
    if any(x.get("unload_scan_closed_at") for x in stop):
        raise HTTPException(409, "Unloading has already been completed for this drop")
    if not all(x.get("arrived_dest_datetime") for x in stop):
        raise HTTPException(409, "The driver must tap Arrived at destination for this drop before unloading")
    summary = lambda: _scan_summary("unload", stop, key, trip_rows)
    actor = _scan_actor(request)
    # A bag already unloaded at this stop is a duplicate: reported, never recorded again.
    hit = next((x for x in stop if _scan_kind_of(_unload_scans(x.get("id")), bag)), None)
    if hit:
        return {"result": "duplicate", "bag_id": bag, "drop": _drop_info(hit, trip_rows),
                "detail": "Bag ID already scanned at this drop", **summary()}
    # Bags picked up for any drop of this stop are accepted, each recorded on its own request.
    owner, kind = None, "original"
    for x in stop:
        m = next((str(b) for b in _unload_reference(x, trip_rows) if str(b).lower() == bag.lower()), None)
        if m is not None:
            owner, bag = x, m       # record the bag exactly as it was picked up
            break
    if owner is None:
        pick = _pickup_scan_row(bag, _scan_base(trip_rows))
        if pick and (pick.get("scan_kind") or "") == "override" and str(bag).lower() in _ov_rejected(_scan_base(trip_rows)):
            return {"result": "failed", "bag_id": bag, "drop": None,
                    "detail": "This bag was not on the manifest and the office rejected it at pickup", **summary()}
        if pick and (pick.get("scan_kind") or "") == "override" and not pick.get("request_id"):
            # A bag forced through at pickup belongs to no drop: it may be unloaded at
            # whichever drop it turns up at - but only once on the whole trip.
            where = next((r for r in _ordered(trip_rows)
                          if _scan_kind_of(_unload_scans(r.get("id")), bag)), None)
            if where:
                return {"result": "duplicate", "bag_id": bag, "drop": _drop_info(where, trip_rows),
                        "detail": f"Override bag already unloaded at drop {_drop_no(where, trip_rows)}",
                        **summary()}
            owner, kind = row, "override"
            bag = str(pick.get("bag_id") or bag)
    if owner is None:
        other, picked = _pickup_owner(bag, trip_rows)
        if other and not any(x.get("id") == other.get("id") for x in stop):
            why = (f"Bag ID belongs to drop {_drop_no(other, trip_rows)} "
                   f"({other.get('account_name') or ''} - {other.get('destination_port_name') or ''}), not this drop")
        elif picked:
            why = "Bag ID was pickup-scanned but is not tied to this drop"
        else:
            why = "Bag ID was not pickup-scanned on this trip"
        return {"result": "failed", "bag_id": bag, "drop": None,
                "other_drop": _drop_info(other, trip_rows) if other and not any(x.get("id") == other.get("id") for x in stop) else None,
                "detail": why, **summary()}
    ok = _record_scan("scan_unload",
                      {"bag_id": bag, "scan_kind": kind, "scanned_by": actor},
                      rid=owner.get("id"), bag=bag)
    if not ok:
        return {"result": "duplicate", "bag_id": bag, "drop": _drop_info(owner, trip_rows),
                "detail": "Bag ID already scanned at this drop", **summary()}
    if not owner.get("start_unloading_datetime"):
        # The first accepted bag is what records Start Unloading.
        _set_milestones([owner], "start_unloading_datetime", actor)
    return {"result": "success", "bag_id": bag, "scan_kind": kind, "drop": _drop_info(owner, trip_rows),
            **summary()}

@app.post("/api/scan/unload/{key}/end")
async def scan_unload_end(key: str, request: Request):
    try:
        body = await request.json() or {}
    except Exception:
        body = {}
    await _geo_begin(request)
    if not isinstance(body, dict):
        body = {}
    rows = _rows_by_unload_key(key)
    if not rows:
        raise HTTPException(404, "This scan link is not valid any more")
    stop, trip_rows = _unload_stop(rows)
    if stop[0].get("unload_scan_closed_at"):
        return _scan_summary("unload", stop, key, trip_rows)
    if not _may_close(request, body, key, trip_rows):
        raise HTTPException(403, "Only the trip's driver, signed in on the scanning app, can end the unloading scan")
    if not all(x.get("arrived_dest_datetime") for x in stop):
        raise HTTPException(409, "The driver must tap Arrived at destination for this drop first")
    # Typed bag counts (no manifest, no scans): {request id: count}; manual_count = the
    # scan link's own request (a stop of one).
    counts = body.get("manual_counts") or {}
    if not isinstance(counts, dict):
        raise HTTPException(400, "manual_counts must be an object")
    counts = dict(counts)
    mc = body.get("manual_count")
    if mc is not None and str(mc).strip() != "":
        counts[str(stop[0].get("id"))] = mc
    by_id = {x.get("id"): x for x in stop}
    clean = {}
    for k, v in counts.items():
        if v is None or str(v).strip() == "":
            continue
        try:
            rid = int(k)
        except (TypeError, ValueError):
            raise HTTPException(400, "Unknown request in manual_counts")
        if rid not in by_id:
            raise HTTPException(400, "That request is not part of this drop")
        if not _unload_count_allowed(by_id[rid], trip_rows):
            raise HTTPException(400, "This drop has scanned bags - its bag count comes from the scans")
        clean[rid] = _clean_count(v, f"Unloading bag count for {by_id[rid].get('request_number') or rid}")
    # Bags were scanned at pickup but none at unloading: the count must be typed first.
    missing = [x for x in stop if _unload_count_required(x, trip_rows) and x.get("id") not in clean]
    if missing:
        raise HTTPException(400, {"code": "count_required",
                                  "detail": "No bag was unload-scanned for " + ", ".join(str(x.get("request_number") or x.get("id")) for x in missing)
                                            + " - type the unloading bag count before ending the unloading scan",
                                  "request_ids": [x.get("id") for x in missing]})
    refs = {x.get("id"): len(_unload_reference(x, trip_rows)) for x in stop if x.get("id") in clean and _unload_count_required(x, trip_rows)}
    now = nows()
    actor = _scan_actor(request)
    for x in stop:
        vals = {"unload_scan_closed_at": now, "revised_qty_src": "unload"}
        if x.get("id") in clean:
            # The typed unloading count becomes the Revised Qty, and Start Unloading is
            # when the driver confirms it (End Unloading still comes from Finish Drop).
            n = clean[x.get("id")]
            vals.update({"unload_manual_count": n, "quantity": n, "revised_qty_src": "unload_count",
                         "start_unloading_datetime": now})
            if x.get("id") in refs:
                # Compared with the bags scanned at pickup for this request.
                vals["unload_count_ref"] = refs[x.get("id")]
        _write_fields(x, vals, actor if x.get("id") in clean else None)
    stop2, trip2 = _unload_stop(_rows_by_unload_key(key) or rows)
    return _scan_summary("unload", stop2, key, trip2)

def _trip_driver(rows):
    did = next((r.get("driver_account_id") for r in rows if r.get("driver_account_id")), None)
    return _driver_row(did) if did else None

def _pickup_scan_row(bag, base):
    k = str(bag).lower()
    return next((x for x in _pickup_scans(base) if str(x.get("bag_id") or "").lower() == k), None)

def _may_close(request, body, key, rows=None):
    """Only the trip's own driver, signed in on the scanning app, may end a scan. Anyone
    else who opens the scan link (another phone scanning the QR code) can scan bags but
    cannot end the pickup or unloading scan."""
    tok = (request.headers.get("X-Scan-Token") or "").strip()
    if not tok:
        return False
    try:
        d = get_driver(request)
    except HTTPException:
        return False
    if rows is None:
        rows = _rows_by_pickup_key(key) or _rows_by_unload_key(key) or []
    want = next((r.get("driver_account_id") for r in rows if r.get("driver_account_id")), None)
    return bool(want) and d.get("id") == want

SCAN_PHOTO_STAGES = {"pickup": "Pickup scan", "unload": "Unloading scan", "drop": ""}
# Where an attachment came from (Masterlist groups them): the scanning app's pickup scan, unloading
# scan or step c of a drop (POD / DO), or uploaded on the request in the web app (manual).
ATT_SOURCE_OF_STAGE = {"pickup": "pickup", "unload": "unload", "drop": "pod"}

@app.post("/api/scan/requests/{rid}/photo")
async def scan_photo(rid: int, request: Request, file: UploadFile = File(...), stage: str = Form("drop")):
    """A photo / file from the scanning app: at the pickup scan, the unloading scan or the
    drop (step c). Any number of files, up to 25 MB in total per request."""
    driver = get_driver(request)
    row = _scan_request_or_404(rid, driver)
    if row.get("status_id") not in (2, 3):
        raise HTTPException(400, "This drop is already finished - photos can no longer be added")
    stage = stage if stage in SCAN_PHOTO_STAGES else "drop"
    existing = ([a for a in _store["attachments"] if a.get("truck_request_id") == rid] if LOCAL_MODE
                else db_q("SELECT * FROM truck_request_attachments WHERE truck_request_id=%s", (rid,)))
    content = await file.read()
    if not content:
        raise HTTPException(400, "The uploaded file is empty")
    _check_attach_room(existing, len(content))
    label = SCAN_PHOTO_STAGES[stage]
    shown_name = ((label + " - ") if label else "") + str(file.filename or "photo.jpg")[:200]
    fid = uuid.uuid4().hex
    raw_ext = os.path.splitext(file.filename or "")[1].lower()
    ext = raw_ext if (len(raw_ext) <= 9 and raw_ext.startswith(".") and raw_ext[1:].isalnum()) else ".jpg"
    fn = f"{fid}{ext}"
    ctype = _att_content_type(file.content_type)
    fp = await _save_att_bytes(rid, fn, content, ctype)
    if LOCAL_MODE:
        att = {"id": nid("attachments"), "truck_request_id": rid, "filename": fn,
               "original_filename": shown_name, "file_size": len(content),
               "file_type": ctype, "storage_path": fp, "uploaded_by": driver.get("username") or "driver",
               "source": ATT_SOURCE_OF_STAGE[stage], "created_at": nows()}
        _store["attachments"].append(att)
        return row2d(att)
    aid = db_i("""INSERT INTO truck_request_attachments (truck_request_id,filename,original_filename,
        file_size,file_type,storage_path,uploaded_by,source) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
        (rid, fn, shown_name, len(content), ctype, fp, driver.get("username") or "driver", ATT_SOURCE_OF_STAGE[stage]))
    return db_1("SELECT * FROM truck_request_attachments WHERE id=%s", (aid,))

def _scan_att_list(rid, driver=None):
    """A drop's attachments for the scanning app: no storage paths; `mine` marks the
    files this driver uploaded (only those can be removed from the phone)."""
    rows = ([row2d(a) for a in _store["attachments"] if a.get("truck_request_id") == rid] if LOCAL_MODE
            else db_q("SELECT id, original_filename, file_size, file_type, uploaded_by, created_at "
                      "FROM truck_request_attachments WHERE truck_request_id=%s ORDER BY id", (rid,)))
    me = (driver or {}).get("username")
    return [{"id": a.get("id"), "original_filename": a.get("original_filename"), "file_size": a.get("file_size"),
             "file_type": a.get("file_type"), "is_image": str(a.get("file_type") or "").startswith("image/"),
             "mine": bool(me) and a.get("uploaded_by") == me} for a in rows]

def _scan_att_or_404(rid, aid):
    att = (next((a for a in _store["attachments"] if a["id"] == aid), None) if LOCAL_MODE
           else db_1("SELECT * FROM truck_request_attachments WHERE id=%s", (aid,)))
    if not att or att.get("truck_request_id") != rid:
        raise HTTPException(404, "Photo not found")
    return att

@app.get("/api/scan/requests/{rid}/attachments/{aid}")
def scan_photo_view(rid: int, aid: int, request: Request):
    """Shows one of the drop's photos / files on the driver's phone."""
    driver = get_driver(request)
    _scan_request_or_404(rid, driver)
    att = _scan_att_or_404(rid, aid)
    return _att_file_response(att, inline=True)

@app.delete("/api/scan/requests/{rid}/attachments/{aid}")
def scan_photo_delete(rid: int, aid: int, request: Request):
    """The driver removes a photo they added, while the drop is not finished yet."""
    driver = get_driver(request)
    row = _scan_request_or_404(rid, driver)
    att = _scan_att_or_404(rid, aid)
    if row.get("end_unloading_datetime") or row.get("status_id") not in (2, 3):
        raise HTTPException(400, "This drop is finished - its photos can no longer be removed here")
    if att.get("uploaded_by") != driver.get("username"):
        raise HTTPException(403, "Only photos you added on this phone can be removed here")
    _delete_att_file(att.get("storage_path", ""))
    if LOCAL_MODE:
        _store["attachments"] = [a for a in _store["attachments"] if a["id"] != aid]
    else:
        db_x("DELETE FROM truck_request_attachments WHERE id=%s", (aid,))
    return {"ok": True, "attachments": _scan_att_list(rid, driver)}

# --- Assigning a driver to a trip -----------------------------------------

def _trip_assign_rows(trip_id, vid=None):
    if trip_id.startswith("req-"):
        try:
            rid = int(trip_id[4:])
        except ValueError:
            raise HTTPException(404, "No active requests for this trip")
        rows = ([_scan_row_names(row2d(r)) for r in _store["truck_requests"]
                 if r["id"] == rid and r.get("status_id") == 2] if LOCAL_MODE
                else db_q(_SCAN_SELECT + " WHERE tr.id=%s AND tr.status_id=2", (rid,)))
    else:
        want = trip_base(trip_id)
        if LOCAL_MODE:
            rows = [_scan_row_names(row2d(r)) for r in _store["truck_requests"]
                    if r.get("status_id") == 2 and r.get("trip_id")
                    and trip_base(r["trip_id"]) == want]
        else:
            allr = db_q(_SCAN_SELECT + " WHERE tr.status_id=2 AND tr.trip_id IS NOT NULL", ())
            rows = [r for r in allr if trip_base(r.get("trip_id")) == want]
    if vid is not None:
        rows = [r for r in rows if _owned_by_vendor(r, vid)]
    if not rows:
        raise HTTPException(404, "No active requests for this trip")
    return rows

def _check_trip_driver(did, rows, vid):
    """The driver account may take this trip: active, same vendor, has a truck of the trip's type."""
    d = _driver_row(did)
    if not d or not d.get("is_active", 1):
        raise HTTPException(404, "Driver account not found or not active")
    if vid is not None and d.get("vendor_id") != vid:
        raise HTTPException(403, "That driver account belongs to another vendor")
    for r in rows:
        if not _owned_by_vendor(r, d.get("vendor_id")):
            raise HTTPException(403, "That driver account belongs to a different vendor than this trip")
    if not d.get("truck_id"):
        raise HTTPException(400, "This driver / fleet account has no truck - set one on the Fleet Management page first")
    want_tt = next((r.get("truck_type_id") for r in rows if r.get("truck_type_id")), None)
    if want_tt and d.get("truck_type_id") and d.get("truck_type_id") != want_tt:
        raise HTTPException(400, "This driver's truck is not the trip's truck type")
    return d

def _trip_has_final_call(rows):
    return bool(rows) and all(r.get("final_call_datetime") for r in rows)

@app.post("/api/trips/{trip_id}/assign-driver")
async def assign_trip_driver(trip_id: str, request: Request):
    """Vendor picks the driver. A trip with a Final Call goes to the driver app straight away
    (and leaves Vendor Truck Assignment). A trip with only an Initial Call (TBC) keeps the
    driver as 'planned': it stays on the page, the driver can be changed any time, and it is
    sent to the driver app when the Final Call is set."""
    u, vid = require_vendor_or_admin(request)
    body = await request.json()
    did = body.get("driver_account_id")
    if not did:
        raise HTTPException(400, "driver_account_id required")
    try:
        did = int(did)
    except (TypeError, ValueError):
        raise HTTPException(400, "driver_account_id must be a number")
    return _assign_or_plan(u, vid, trip_id, did, _trip_assign_rows(trip_id, vid))

def _assign_or_plan(u, vid, trip_id, did, rows):
    """Assign the driver (Final Call set, or a driver already on the trip) or keep them as the
    planned driver (no Final Call yet)."""
    if any(r.get("driver_account_id") or r.get("assigned_truck_id") for r in rows) or _trip_has_final_call(rows):
        return _assign_driver_core(u, vid, trip_id, did, rows)
    d = _check_trip_driver(did, rows, vid)
    for r in rows:
        _write_fields(r, {"planned_driver_account_id": did}, u.get("email", ""))
    return {"ok": True, "planned": True, "trip_id": _scan_base(rows), "assigned": len(rows),
            "driver_account_id": did, "truck_id": d.get("truck_id"),
            "plate_number": _truck_plate(d.get("truck_id")), "status_id": 2}

@app.delete("/api/trips/{base}/planned-driver")
def clear_planned_driver(base: str, request: Request):
    """Vendor removes the driver picked for a trip that has no Final Call yet."""
    u, vid = require_vendor_or_admin(request)
    rows = _trip_assign_rows(base, vid)
    for r in rows:
        if r.get("planned_driver_account_id"):
            _write_fields(r, {"planned_driver_account_id": None}, u.get("email", ""))
    return {"ok": True, "trip_id": _scan_base(rows)}

def _assign_driver_core(u, vid, trip_id, did, rows=None):
    """Put the driver (and their truck) on the trip: it appears in the driver app."""
    if rows is None:
        rows = _trip_assign_rows(trip_id, vid)
    d = _check_trip_driver(did, rows, vid)
    tid = d.get("truck_id")
    base = _scan_base(rows)
    prev_drivers = {r.get("driver_account_id") for r in rows}
    _assign_truck_core(u, vid, trip_id, tid, keep_status=True)
    rows = _trip_assign_rows(trip_id, vid)
    pk = next((r.get("pickup_scan_key") for r in rows if r.get("pickup_scan_key")), None) \
        or secrets.token_hex(16)
    for r in rows:
        vals = {"driver_account_id": did}
        if r.get("planned_driver_account_id"):
            vals["planned_driver_account_id"] = None
        if not r.get("pickup_scan_key"):
            vals["pickup_scan_key"] = pk
        if not r.get("unload_scan_key"):
            vals["unload_scan_key"] = secrets.token_hex(16)
        _write_fields(r, vals, u.get("email", ""))
    if rows:
        # Several origin ports (same city): one pickup scan link per pickup stop.
        _ensure_pickup_keys(_rows_for_base(base) or [], u.get("email", ""))
    if rows and prev_drivers != {did}:
        # Google Chat: a new driver on this trip (not a repeat save of the same driver).
        alert_trip("driver_assigned", _scan_base(rows),
                   "reassigned" if (prev_drivers - {None, did}) else None)
    return {"ok": True, "trip_id": base, "assigned": len(rows),
            "driver_account_id": did, "truck_id": tid,
            "plate_number": _truck_plate(tid), "status_id": 2,
            "pickup_scan_key": pk}

def _restore_drop_order(ordered_ids):
    """Number a freed trip's requests 1..n in their previous order."""
    def _relettered(tid, seq):
        # Keep the trip letter in step with the drop number ('X-00086-D' -> 'X-00086-A').
        if not tid:
            return tid
        base = trip_base(tid)
        return f"{base}-{_trip_letter(seq)}" if base and base != tid else tid
    for i, rid in enumerate(ordered_ids):
        if LOCAL_MODE:
            for x in _store["truck_requests"]:
                if x["id"] == rid:
                    x["drop_sequence"] = i + 1
                    x["trip_id"] = _relettered(x.get("trip_id"), i + 1)
                    break
        else:
            cur = db_1("SELECT trip_id FROM truck_requests WHERE id=%s", (rid,)) or {}
            db_x("UPDATE truck_requests SET drop_sequence=%s, trip_id=%s WHERE id=%s",
                 (i + 1, _relettered(cur.get("trip_id"), i + 1), rid))
    # ...then letters by stop (same destination back to back share a letter).
    bases = set()
    for rid in ordered_ids:
        row = (next((x for x in _store["truck_requests"] if x["id"] == rid), None) if LOCAL_MODE
               else db_1("SELECT trip_id FROM truck_requests WHERE id=%s", (rid,)))
        if row and row.get("trip_id"):
            bases.add(trip_base(row["trip_id"]))
    for b in bases:
        reletter_trip(b)

FINAL_CALL_PAGE = "vendor-trucks"

def _parse_final_call(v):
    s = str(v or "").strip().replace("T", " ")
    for fmt, n in (("%Y-%m-%d %H:%M:%S", 19), ("%Y-%m-%d %H:%M", 16)):
        try:
            d = datetime.strptime(s[:n], fmt)
        except ValueError:
            continue
        if 2000 <= d.year <= 2100:
            return d.strftime("%Y-%m-%d %H:%M:%S")
        break
    raise HTTPException(400, "Enter the Final Call date and time")

@app.put("/api/trips/{base}/final-call")
async def set_trip_final_call(base: str, request: Request):
    """Set or change the Final Call of a trip still waiting for a driver (Vendor Truck
    Assignment). Internal users whose role has that page only - never vendors."""
    u = get_user(request)
    role = u.get("role", "")
    if is_vendor_role(role) or role in ("vendor", DRIVER_FLEET_ROLE, "new_user", "viewer") or not has_page(u, FINAL_CALL_PAGE):
        raise HTTPException(403, "Only internal users with Vendor Truck Assignment can set the Final Call")
    try:
        body = await request.json()
    except Exception:
        body = {}
    fc = _parse_final_call((body or {}).get("final_call_datetime") if isinstance(body, dict) else None)
    rows = [r for r in _rows_for_base(base) if r.get("status_id") == 2]
    if not rows:
        raise HTTPException(404, "Trip not found (or it is no longer Allocated)")
    if any(r.get("driver_account_id") or r.get("assigned_truck_id") for r in rows):
        raise HTTPException(400, "A driver is already assigned to this trip - the Final Call can only be set before that")
    who = u.get("email", "")
    stamp = nows()
    rids = [int(r["id"]) for r in rows]
    before = next((to_gmt8(r.get("final_call_datetime")) for r in rows if r.get("final_call_datetime")), None)
    if LOCAL_MODE:
        for x in _store["truck_requests"]:
            if x["id"] in rids:
                x["final_call_datetime"] = fc
                x["updated_by"] = who
                x["updated_at"] = stamp
    else:
        db_x("UPDATE truck_requests SET final_call_datetime=%s, updated_by=%s, updated_at=%s WHERE id IN %s AND status_id=2"
             " AND driver_account_id IS NULL AND assigned_truck_id IS NULL",
             (fc, who, stamp, rids))
    out = {"ok": True, "trip_id": base, "final_call_datetime": fc, "previous": before, "updated": len(rids)}
    # A driver the vendor picked before the Final Call: the trip now goes to the driver app.
    planned = next((r.get("planned_driver_account_id") for r in rows if r.get("planned_driver_account_id")), None)
    if planned:
        try:
            res = _assign_driver_core(u, None, base, int(planned))
            out["driver_assigned"] = {"driver_account_id": res.get("driver_account_id"),
                                      "plate_number": res.get("plate_number")}
        except HTTPException as e:
            # e.g. the account was switched off meanwhile: the vendor picks a driver again.
            for r in [x for x in _rows_for_base(base) if x.get("status_id") == 2]:
                if r.get("planned_driver_account_id"):
                    _write_fields(r, {"planned_driver_account_id": None}, who)
            out["driver_not_assigned"] = str(e.detail)
    return out

def _require_vt_internal(request, what):
    """Internal users whose role has Vendor Truck Assignment - never vendors, drivers or viewers."""
    u = get_user(request)
    role = u.get("role", "")
    if is_vendor_role(role) or role in ("vendor", DRIVER_FLEET_ROLE, "new_user", "viewer") or not has_page(u, FINAL_CALL_PAGE):
        raise HTTPException(403, f"Only internal users with Vendor Truck Assignment can {what}")
    return u

def _vt_open_rows(base):
    """The trip's requests while it is still waiting for its driver on Vendor Truck Assignment."""
    rows = [r for r in _rows_for_base(base) if r.get("status_id") == 2]
    if not rows:
        raise HTTPException(404, "Trip not found (or it is no longer Allocated)")
    if any(r.get("driver_account_id") or r.get("assigned_truck_id") for r in rows):
        raise HTTPException(400, "A driver is already assigned to this trip - it is no longer on Vendor Truck Assignment")
    return sorted(rows, key=lambda x: (x.get("drop_sequence") is None, x.get("drop_sequence") or 0, x["id"]))

def _vendor_name(vid):
    if not vid:
        return ""
    if LOCAL_MODE:
        return next((v["name"] for v in _store["vendors"] if v["id"] == vid), "")
    row = db_1("SELECT name FROM vendors WHERE id=%s", (vid,))
    return (row or {}).get("name") or ""

def _tt_name(tt_id):
    if not tt_id:
        return ""
    if LOCAL_MODE:
        return next((t["name"] for t in _store["truck_types"] if t["id"] == tt_id), "")
    row = db_1("SELECT name FROM truck_types WHERE id=%s", (tt_id,))
    return (row or {}).get("name") or ""

def _log_trip_change(rows, kind, old_trip, new_trip, old_v, new_v, reason, who):
    stamp = nows()
    for r in rows:
        rec = {"truck_request_id": r["id"], "change_type": kind, "old_trip_id": old_trip, "new_trip_id": new_trip,
               "old_value": (old_v or "")[:255], "new_value": (new_v or "")[:255], "reason": reason or None,
               "changed_by": who, "created_at": stamp}
        if LOCAL_MODE:
            _store.setdefault("trip_change_log", []).append(dict(rec, id=nid("trip_change_log")))
        else:
            db_i("""INSERT INTO trip_change_log (truck_request_id,change_type,old_trip_id,new_trip_id,old_value,new_value,reason,changed_by,created_at)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""", tuple(rec.values()))

def _trip_changes(rid):
    if LOCAL_MODE:
        out = [row2d(x) for x in _store.get("trip_change_log", []) if x.get("truck_request_id") == rid]
    else:
        out = db_q("SELECT * FROM trip_change_log WHERE truck_request_id=%s ORDER BY id", (rid,))
    return sorted(out, key=lambda x: x.get("id") or 0)

def _reprice_trip(rows, vendor_id, tt_id, who):
    """New estimated cost of every drop for a (new) vendor / truck type."""
    primary = next((r.get("destination_port_id") for r in rows if r.get("drop_sequence") == 1),
                   rows[0].get("destination_port_id") if rows else None)
    for r in rows:
        est = price_request(r, vendor_id, tt_id, primary)[1]
        _write_fields(r, {"estimated_cost": est or 0}, who)

VT_REASON_MAX = 500
LOW_UTILISATION_PCT = 85

@app.post("/api/trips/{base}/switch-vendor")
async def switch_trip_vendor(base: str, request: Request):
    """Internal users move a trip still waiting for its driver to another vendor. A reason is
    required. The driver picked by the old vendor is removed and a new trip ID (with the new
    vendor's prefix) replaces the old one everywhere (Masterlist, alerts...)."""
    u = _require_vt_internal(request, "switch the vendor of a trip")
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    reason = str(body.get("reason") or "").strip()
    if not reason:
        raise HTTPException(400, "Enter the reason for changing the vendor")
    reason = reason[:VT_REASON_MAX]
    try:
        new_vid = int(body.get("vendor_id"))
    except (TypeError, ValueError):
        raise HTTPException(400, "Choose the new vendor")
    if LOCAL_MODE:
        ven = next((v for v in _store["vendors"] if v["id"] == new_vid and v.get("is_active", True)), None)
    else:
        ven = db_1("SELECT id, name FROM vendors WHERE id=%s AND is_active=1", (new_vid,))
    if not ven:
        raise HTTPException(400, "Vendor not found")
    rows = _vt_open_rows(base)
    old_vid = next((r.get("vendor_id") for r in rows if r.get("vendor_id")), None)
    if old_vid == new_vid:
        raise HTTPException(400, "The trip is already with this vendor")
    old_base = _scan_base(rows)
    new_base = f"{trip_prefix_for_vendor(new_vid)}-{next_seq_string('trip', width0=5)}"
    who = u.get("email", "")
    tt_id = next((r.get("truck_type_id") for r in rows if r.get("truck_type_id")), None)
    letters = trip_stop_letters(rows)   # same destination back to back share a letter
    for i, r in enumerate(rows):
        _write_fields(r, {"vendor_id": new_vid, "trip_id": f"{new_base}-{letters[r['id']]}",
                          "planned_driver_account_id": None}, who)
    _reprice_trip(rows, new_vid, tt_id, who)
    _log_trip_change(rows, "vendor", old_base, new_base, _vendor_name(old_vid), ven.get("name"), reason, who)
    return {"ok": True, "old_trip_id": old_base, "trip_id": new_base, "vendor_id": new_vid,
            "vendor_name": ven.get("name"), "requests": len(rows)}

@app.post("/api/trips/{base}/truck-type")
async def change_trip_truck_type(base: str, request: Request):
    """Internal users change the truck type of a trip that has no Final Call yet. Below 85%
    truck utilisation on the new type the change needs confirm_low_utilisation (the page asks
    first). A driver picked for a truck of another type is removed."""
    u = _require_vt_internal(request, "change the truck type of a trip")
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    try:
        tt_id = int(body.get("truck_type_id"))
    except (TypeError, ValueError):
        raise HTTPException(400, "Choose the new truck type")
    if LOCAL_MODE:
        tt = next((t for t in _store["truck_types"] if t["id"] == tt_id and t.get("is_active", True)), None)
    else:
        tt = db_1("SELECT id, name FROM truck_types WHERE id=%s AND is_active=1", (tt_id,))
    if not tt:
        raise HTTPException(400, "Truck type not found")
    rows = _vt_open_rows(base)
    if _trip_has_final_call(rows):
        raise HTTPException(400, "This trip has a Final Call - its truck type can no longer be changed")
    old_tt = next((r.get("truck_type_id") for r in rows if r.get("truck_type_id")), None)
    if old_tt == tt_id:
        raise HTTPException(400, "The trip already has this truck type")
    units, cap, pct = _trip_util(rows, tt_id)
    low = pct is not None and pct < LOW_UTILISATION_PCT
    if low and not body.get("confirm_low_utilisation"):
        raise HTTPException(409, {"code": "low_utilisation", "utilisation": pct,
                                  "detail": f"Truck utilisation on {tt.get('name')} would be {pct}% (below {LOW_UTILISATION_PCT}%)"})
    who = u.get("email", "")
    planned = next((r.get("planned_driver_account_id") for r in rows if r.get("planned_driver_account_id")), None)
    drop_planned = False
    if planned:
        d = _driver_row(planned)
        drop_planned = not d or d.get("truck_type_id") != tt_id
    for r in rows:
        vals = {"truck_type_id": tt_id}
        if drop_planned:
            vals["planned_driver_account_id"] = None
        _write_fields(r, vals, who)
    vid = next((r.get("vendor_id") for r in rows if r.get("vendor_id")), None)
    _reprice_trip(rows, vid, tt_id, who)
    trip = _scan_base(rows)
    _log_trip_change(rows, "truck_type", trip, trip, _tt_name(old_tt), tt.get("name"),
                     str(body.get("reason") or "").strip()[:VT_REASON_MAX], who)
    return {"ok": True, "trip_id": trip, "truck_type_id": tt_id, "truck_type_name": tt.get("name"),
            "utilisation": pct, "low_utilisation": low, "planned_driver_removed": drop_planned}

@app.post("/api/trips/{base}/cancel-allocation")
def cancel_trip_allocation(base: str, request: Request):
    """Admin / Master Admin: take a trip back from its vendor before a driver is assigned.
    Every Allocated request on the trip goes back to Pending (no trip, vendor, truck type,
    drop number, Final Call or estimated cost) and reappears on Pending Allocation to Vendors."""
    user = require_admin(request)
    email = user.get("email", "")
    rows = _rows_for_base(base)
    if not rows:
        raise HTTPException(404, "Trip not found")
    if any(r.get("driver_account_id") or r.get("assigned_truck_id") for r in rows if r.get("status_id") in (2, 3, 6)):
        raise HTTPException(400, "A driver / truck is already assigned to this trip - remove the driver first")
    if any(r.get("status_id") in (3, 6) for r in rows):
        raise HTTPException(400, "Only a trip whose requests are all Allocated can be cancelled")
    rids = [r["id"] for r in rows if r.get("status_id") == 2]
    if not rids:
        raise HTTPException(400, "This trip has no Allocated requests to cancel")
    stamp = nows()
    reset = {"status_id": 1, "assigned_truck_id": None, "drop_sequence": None, "trip_id": None,
             "estimated_cost": 0, "actual_cost": 0, "truck_type_id": None, "vendor_id": None,
             "final_call_datetime": None, "planned_driver_account_id": None}
    if LOCAL_MODE:
        for x in _store["truck_requests"]:
            if x["id"] in rids:
                x.update(reset); x["updated_by"] = email; x["updated_at"] = stamp
        for rid in rids:
            if not any(pa["truck_request_id"] == rid and pa.get("is_accepted") is None for pa in _store["pending_allocations"]):
                _store["pending_allocations"].append({"id": nid("pending_allocations"), "truck_request_id": rid,
                    "suggested_truck_id": None, "suggestion_reason": "Trip cancelled - back to pending",
                    "is_accepted": None, "allocated_by": None, "allocated_at": None, "created_at": stamp})
    else:
        # The ID list is one parameter (PyMySQL expands it to (1,2,3)); no SQL text is built.
        db_x("""UPDATE truck_requests SET status_id=1, assigned_truck_id=NULL, drop_sequence=NULL, trip_id=NULL,
            estimated_cost=0, actual_cost=0, truck_type_id=NULL, vendor_id=NULL, final_call_datetime=NULL,
            planned_driver_account_id=NULL,
            updated_by=%s, updated_at=%s WHERE id IN %s AND status_id=2""", (email, stamp, [int(i) for i in rids]))
        for rid in rids:
            if not db_1("SELECT id FROM pending_allocations WHERE truck_request_id=%s AND is_accepted IS NULL", (rid,)):
                db_i("INSERT INTO pending_allocations (truck_request_id,suggestion_reason) VALUES (%s,%s)",
                     (rid, "Trip cancelled - back to pending"))
    for rid in rids:
        _log_status(rid, 2, 1, "Vendor Truck Assignment: Cancel Trip", email)
    return {"ok": True, "trip_id": base, "reverted": len(rids),
            "request_numbers": [r.get("request_number") for r in rows if r["id"] in rids]}

@app.post("/api/requests/{rid}/unassign-driver")
async def unassign_driver(rid: int, request: Request):
    vid, u = vendor_scope(request)
    if vid is None and u.get("role") != "master_admin":
        raise HTTPException(403, "Only Master Admin or a vendor can remove a driver")
    if LOCAL_MODE:
        row = row2d(next((x for x in _store["truck_requests"] if x["id"] == rid), None))
    else:
        row = db_1("SELECT * FROM truck_requests WHERE id=%s", (rid,))
    if not row:
        raise HTTPException(404, "Request not found")
    if vid is not None and not _owned_by_vendor(row, vid):
        raise HTTPException(404, "That request is not on your vendor")
    if row.get("status_id") != 2:
        raise HTTPException(400, "A driver can only be removed while the trip is Allocated")
    base = _trip_key_of(row)
    rows = [r for r in _rows_for_base(base) if r.get("status_id") == 2] or [row]
    clears = {k: None for k in ("driver_account_id", "late_reason", "unloading_remarks", "pickup_remarks", "pickup_scan_key",
                                "pickup_scan_closed_at", "unload_scan_key",
                                "unload_scan_closed_at", "pickup_driver_name", "pickup_driver_email") + tuple(MILESTONE_FIELDS)}
    for r in rows:
        _write_fields(r, clears, u.get("email", ""))
    rids = [r.get("id") for r in rows]
    # Remember the trip's own drop order before the truck comes off: freeing the
    # truck blanks drop_sequence, but the trip keeps its drops (1, 2, 3...) so it
    # goes back on the assignment list exactly as it was.
    order = [r.get("id") for r in sorted(rows, key=lambda x: (x.get("drop_sequence") is None,
                                                              x.get("drop_sequence") or 0,
                                                              x.get("id")))]
    freed = _free_truck_assignment(rids, u.get("email", ""))
    _restore_drop_order(order)
    if LOCAL_MODE:
        _store["scan_pickup"] = [s for s in _store["scan_pickup"] if s.get("trip_base") != base]
        _store["scan_unload"] = [s for s in _store["scan_unload"] if s.get("request_id") not in rids]
        for d in _store["driver_accounts"]:
            if d.get("active_trip_id") == base:
                d["active_trip_id"] = None
    else:
        db_x("DELETE FROM scan_pickup_items WHERE trip_base=%s", (base,))
        if rids:
            db_x("DELETE FROM scan_unload_items WHERE request_id IN (%s)" % ",".join(["%s"] * len(rids)),
                 tuple(rids))
        db_x("UPDATE driver_accounts SET active_trip_id=NULL,updated_at=NOW() WHERE active_trip_id=%s",
             (base,))
    return {"ok": True, "trip_id": base, "cleared": len(rows),
            "trucks_freed": len(freed)}

# --- Scan CSV downloads ----------------------------------------------------

@app.get("/api/trips/{base}/pickup-scan/download")
def download_pickup_scan(base: str, request: Request, format: str = "xlsx"):
    scope_vid, _ = vendor_scope(request)
    rows = _rows_for_base(base)
    if not rows:
        raise HTTPException(404, "Not found")
    if scope_vid is not None:
        rows = [r for r in rows if _owned_by_vendor(r, scope_vid)]
        if not rows:
            raise HTTPException(404, "Not found")
    if not any(r.get("pickup_scan_closed_at") for r in rows):
        raise HTTPException(409, "Pickup scanning is still open for this trip - end scanning first")
    scans = _pickup_scans(_scan_base(rows))
    expected = _expected_pickup_ids(rows)
    label = str(base)
    # Override bags (on no manifest) take the drop where they were unloaded, if any.
    placed = {}
    for r in rows:
        for us in _unload_scans(r.get("id")):
            placed.setdefault(str(us.get("bag_id") or "").lower(), r)
    return _scan_csv(rows, scans, expected, f"{label}-pickup", fmt=format, placed=placed,
                     notes=_ov_note(_scan_base(rows), rows))

@app.get("/api/requests/{rid}/unload-scan/download")
def download_unload_scan(rid: int, request: Request, format: str = "xlsx"):
    scope_vid, _ = vendor_scope(request)
    if LOCAL_MODE:
        row = row2d(next((x for x in _store["truck_requests"] if x["id"] == rid), None))
    else:
        row = db_1("SELECT * FROM truck_requests WHERE id=%s", (rid,))
    if not row:
        raise HTTPException(404, "Not found")
    if scope_vid is not None and not _owned_by_vendor(row, scope_vid):
        raise HTTPException(404, "Not found")
    if not row.get("unload_scan_closed_at"):
        raise HTTPException(409, "Unloading is still open for this drop - end scanning first")
    trip_rows = _rows_for_base(_scan_base([row])) or [row]
    scans = _unload_scans(rid)
    ref = _unload_reference(row, trip_rows)
    label = str(row.get("request_number") or f"request-{rid}")
    return _scan_csv([_scan_row_names(row) if LOCAL_MODE else
                      (db_1(_SCAN_SELECT + " WHERE tr.id=%s", (rid,)) or row)],
                     scans, ref, f"{label}-unloading", fmt=format)

# ---------------------------------------------------------------------------
# Vendor Rates
# ---------------------------------------------------------------------------

@app.get("/api/vendor-rates")
def list_rates(request: Request, vendor_name: Optional[str] = None, origin_city: Optional[str] = None,
               destination_city: Optional[str] = None, truck_type_id: Optional[str] = None,
               vendor_id: Optional[str] = None, current_only: int = 0,
               origin_port_id: Optional[int] = None, destination_port_id: Optional[int] = None):
    """Rate cards (by origin city -> destination city). origin_city / destination_city take
    several cities separated by '|'; current_only=1 leaves out cards whose Valid end date passed."""
    require_page_unlock(request, "rates")
    get_user(request)
    return _rate_rows(vendor_name, origin_city, destination_city, truck_type_id, vendor_id, current_only,
                      origin_port_id, destination_port_id)

def _rate_rows(vendor_name=None, origin_city=None, destination_city=None, truck_type_id=None, vendor_id=None,
               current_only=0, origin_port_id=None, destination_port_id=None):
    if LOCAL_MODE:
        rates = [row2d(r) for r in _store["vendor_rates"] if r.get("is_active", True)]
        for r in rates:
            r["truck_type_name"] = next((t["name"] for t in _store["truck_types"] if t["id"] == r.get("truck_type_id")), "")
            r["origin_port_name"] = next((p["name"] for p in _store["ports"] if p["id"] == r.get("origin_port_id")), "")
            r["destination_port_name"] = next((p["name"] for p in _store["ports"] if p["id"] == r.get("destination_port_id")), "")
            v = next((x for x in _store["vendors"] if x["id"] == r.get("vendor_id")), None)
            if v: r["vendor_name"] = v["name"]
    else:
        rates = db_q("""SELECT vr.*, tt.name as truck_type_name, po.name as origin_port_name, pd.name as destination_port_name,
            COALESCE(v.name, vr.vendor_name) AS vendor_name
            FROM vendor_rates vr LEFT JOIN truck_types tt ON vr.truck_type_id=tt.id
            LEFT JOIN ports po ON vr.origin_port_id=po.id LEFT JOIN ports pd ON vr.destination_port_id=pd.id
            LEFT JOIN vendors v ON v.id=vr.vendor_id
            WHERE vr.is_active=1 ORDER BY vr.vendor_name, vr.effective_date DESC""")
        rates = [row2d(r) for r in rates]
    for r in rates:
        r["origin_city"] = card_origin_city(r)
        r["destination_city"] = card_dest_city(r)
        r["additional_drop_rate"] = r.get("default_rate")
    today = datetime.now(_GMT8).strftime("%Y-%m-%d")
    oc = {city_norm(c) for c in str(origin_city or "").split("|") if city_norm(c)}
    dc = {city_norm(c) for c in str(destination_city or "").split("|") if city_norm(c)}
    tts, vids = _id_list(truck_type_id), _id_list(vendor_id)
    out = []
    for r in rates:
        if vendor_name and vendor_name.lower() not in (r.get("vendor_name") or "").lower(): continue
        if oc and city_norm(r["origin_city"]) not in oc: continue
        if dc and city_norm(r["destination_city"]) not in dc: continue
        if tts and r.get("truck_type_id") not in tts: continue
        if vids and r.get("vendor_id") not in vids: continue
        if origin_port_id and city_norm(r["origin_city"]) != city_norm(port_city(origin_port_id)): continue
        if destination_port_id and city_norm(r["destination_city"]) != city_norm(port_city(destination_port_id)): continue
        if current_only and r.get("expiry_date") and str(r["expiry_date"])[:10] < today: continue
        out.append(r)
    return out

def rate_city_list():
    """Every city of the Master Library ports (a port with no city counts as its own name)."""
    seen = {}
    for c in _port_city_map(force=True).values():
        if c and city_norm(c) not in seen:
            seen[city_norm(c)] = c
    return sorted(seen.values(), key=lambda v: v.lower())

def _resolve_city(name, cities=None):
    """A typed / picked city -> the Master Library spelling (None when unknown)."""
    n = city_norm(name)
    if not n:
        return None
    for c in (cities if cities is not None else rate_city_list()):
        if city_norm(c) == n:
            return c
    return None

@app.get("/api/rate-cities")
def rate_cities(request: Request):
    get_user(request)
    return rate_city_list()

def _clean_pct(body, key):
    if key not in body:
        return
    v = body.get(key)
    if v is None or str(v).strip() == "":
        body[key] = None
        return
    try:
        f = float(v)
    except (TypeError, ValueError):
        raise HTTPException(400, f"{key} must be a number")
    if f < 0 or f > 100:
        raise HTTPException(400, f"{key} must be between 0 and 100")
    body[key] = round(f, 2)


def _city_port(city):
    """A Master Library port of a city (kept on the card for older reports)."""
    n = city_norm(city)
    for pid, c in _port_city_map().items():
        if city_norm(c) == n:
            return pid
    return None

def _ranges_overlap(a_start, a_end, b_start, b_end):
    a_s, b_s = str(a_start or "0000-00-00")[:10], str(b_start or "0000-00-00")[:10]
    a_e, b_e = str(a_end or "9999-12-31")[:10], str(b_end or "9999-12-31")[:10]
    return a_s <= b_e and b_s <= a_e

def _valid_date(v, label, required=False):
    s = str(v or "").strip()[:10]
    if not s:
        if required:
            raise HTTPException(400, f"{label} is required")
        return None
    try:
        datetime.strptime(s, "%Y-%m-%d")
    except ValueError:
        raise HTTPException(400, f"{label} must be a date (YYYY-MM-DD)")
    return s

def _money(v, label, required=False):
    if v is None or str(v).strip() == "":
        if required:
            raise HTTPException(400, f"{label} is required")
        return 0.0
    try:
        f = float(str(v).replace(",", "").replace("₱", "").strip())
    except (TypeError, ValueError):
        raise HTTPException(400, f"{label} must be a number")
    if f < 0:
        raise HTTPException(400, f"{label} cannot be negative")
    return round(f, 2)

def _rate_clean(body, cur=None):
    """Checks a rate card (new, or cur with the changes in body) and returns the stored fields:
    vendor, truck type, origin city, destination city, Rate/Trip, Additional drop rate,
    Foul Trip %, Valid start date (required) and Valid end date (optional)."""
    cur = cur or {}
    g = lambda k, *alt: body[k] if k in body else next((body[a] for a in alt if a in body), cur.get(k))
    try:
        vendor_id = int(g("vendor_id")) if g("vendor_id") not in (None, "") else None
        tt_id = int(g("truck_type_id")) if g("truck_type_id") not in (None, "") else None
    except (TypeError, ValueError):
        raise HTTPException(400, "Invalid vendor or truck type")
    if not vendor_id: raise HTTPException(400, "Vendor is required")
    if not tt_id: raise HTTPException(400, "Truck Type is required")
    if LOCAL_MODE:
        v = next((x for x in _store["vendors"] if x["id"] == vendor_id), None)
        t = next((x for x in _store["truck_types"] if x["id"] == tt_id), None)
    else:
        v = db_1("SELECT id, name FROM vendors WHERE id=%s", (vendor_id,))
        t = db_1("SELECT id FROM truck_types WHERE id=%s", (tt_id,))
    if not v: raise HTTPException(400, "Unknown vendor")
    if not t: raise HTTPException(400, "Unknown truck type")
    cities = rate_city_list()
    oc_in = body.get("origin_city") if "origin_city" in body else (port_city(body["origin_port_id"]) if body.get("origin_port_id") else card_origin_city(cur))
    dc_in = body.get("destination_city") if "destination_city" in body else (port_city(body["destination_port_id"]) if body.get("destination_port_id") else card_dest_city(cur))
    oc, dc = _resolve_city(oc_in, cities), _resolve_city(dc_in, cities)
    if not oc: raise HTTPException(400, "Origin City is required and must be a city of the Master Library ports" if not str(oc_in or "").strip() else f"Unknown Origin City: {oc_in}")
    if not dc: raise HTTPException(400, "Destination City is required and must be a city of the Master Library ports" if not str(dc_in or "").strip() else f"Unknown Destination City: {dc_in}")
    rate = _money(g("rate_per_trip"), "Rate/Trip", required=True)
    if rate <= 0: raise HTTPException(400, "Rate/Trip must be greater than 0")
    add = _money(g("additional_drop_rate", "default_rate"), "Additional drop rate")
    foul = g("foul_trip_pct")
    tmp = {"foul_trip_pct": foul}
    _clean_pct(tmp, "foul_trip_pct")
    start = _valid_date(g("effective_date", "valid_start"), "Valid start date", required=True)
    end = _valid_date(g("expiry_date", "valid_end"), "Valid end date")
    if end and end < start: raise HTTPException(400, "Valid end date cannot be before the Valid start date")
    return {"vendor_id": vendor_id, "vendor_name": v.get("name") or body.get("vendor_name") or cur.get("vendor_name") or "",
            "truck_type_id": tt_id, "origin_city": oc, "destination_city": dc,
            "origin_port_id": _city_port(oc), "destination_port_id": _city_port(dc),
            "rate_per_trip": rate, "default_rate": add, "foul_trip_pct": tmp["foul_trip_pct"],
            "effective_date": start, "expiry_date": end}

def _rate_overlaps(rec, skip_ids=(), others=None):
    """Another card of the same vendor / truck type / origin city / destination city whose
    valid dates overlap rec's (only one card may price a trip on any date)."""
    pool = others if others is not None else _rate_rows()
    for o in pool:
        if o.get("id") in skip_ids or (rec.get("id") and o.get("id") == rec.get("id")):
            continue
        if (o.get("vendor_id"), o.get("truck_type_id")) != (rec["vendor_id"], rec["truck_type_id"]):
            continue
        if city_norm(card_origin_city(o)) != city_norm(rec["origin_city"]) or city_norm(card_dest_city(o)) != city_norm(rec["destination_city"]):
            continue
        if _ranges_overlap(o.get("effective_date"), o.get("expiry_date"), rec["effective_date"], rec["expiry_date"]):
            return o
    return None

def _overlap_msg(o):
    return (f"overlaps rate #{o.get('id')} ({o.get('vendor_name') or ''}, valid {str(o.get('effective_date') or '')[:10]}"
            f" to {str(o.get('expiry_date') or '')[:10] or 'no end date'}) - set that rate's Valid end date first")

RATE_STORE_KEYS = ("vendor_id", "vendor_name", "truck_type_id", "origin_city", "destination_city", "origin_port_id",
                   "destination_port_id", "rate_per_trip", "default_rate", "foul_trip_pct", "effective_date", "expiry_date")

def _rate_save(rec, rid=None):
    """Insert (rid None) or update a cleaned rate card; returns its id."""
    if LOCAL_MODE:
        if rid:
            for r in _store["vendor_rates"]:
                if r["id"] == rid:
                    r.update({k: rec[k] for k in RATE_STORE_KEYS})
                    r["destination_drops"] = []
                    r["updated_at"] = nows()
                    return rid
            raise HTTPException(404, "Rate not found")
        rid = nid("vendor_rates")
        _store["vendor_rates"].append({"id": rid, **{k: rec[k] for k in RATE_STORE_KEYS}, "destination_drops": [],
                                       "fuel_surcharge_pct": None, "is_active": True, "created_at": nows(), "updated_at": nows()})
        return rid
    if rid:
        db_x("""UPDATE vendor_rates SET vendor_id=%s, vendor_name=%s, truck_type_id=%s, origin_city=%s, destination_city=%s,
            origin_port_id=%s, destination_port_id=%s, rate_per_trip=%s, default_rate=%s, foul_trip_pct=%s,
            effective_date=%s, expiry_date=%s, destination_drops=NULL WHERE id=%s""",
             tuple(rec[k] for k in RATE_STORE_KEYS) + (rid,))
        return rid
    return db_i("""INSERT INTO vendor_rates (vendor_id, vendor_name, truck_type_id, origin_city, destination_city,
        origin_port_id, destination_port_id, rate_per_trip, default_rate, foul_trip_pct, effective_date, expiry_date)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""", tuple(rec[k] for k in RATE_STORE_KEYS))

def _rate_get(rid):
    if LOCAL_MODE:
        r = next((x for x in _store["vendor_rates"] if x["id"] == rid and x.get("is_active", True)), None)
        return row2d(r) if r else None
    return db_1("SELECT * FROM vendor_rates WHERE id=%s AND is_active=1", (rid,))

@app.post("/api/vendor-rates")
async def create_rate(request: Request):
    require_page_unlock(request, "rates")
    require_admin(request)
    body = await request.json()
    rec = _rate_clean(body)
    o = _rate_overlaps(rec)
    if o:
        raise HTTPException(400, "This rate " + _overlap_msg(o))
    rid = _rate_save(rec)
    backfill_rate_estimated_costs(rec["vendor_id"], rec["truck_type_id"], rec["origin_city"])
    refresh_history_costs()
    return _rate_get(rid)

@app.put("/api/vendor-rates/{rid}")
async def update_rate(rid: int, request: Request):
    require_page_unlock(request, "rates")
    require_admin(request)
    body = await request.json()
    cur = _rate_get(rid)
    if not cur:
        raise HTTPException(404, "Not found")
    rec = _rate_clean(body, cur)
    o = _rate_overlaps(rec, skip_ids=(rid,))
    if o:
        raise HTTPException(400, "This rate " + _overlap_msg(o))
    _rate_save(rec, rid)
    backfill_rate_estimated_costs(rec["vendor_id"], rec["truck_type_id"], rec["origin_city"])
    if (cur.get("vendor_id"), cur.get("truck_type_id"), city_norm(card_origin_city(cur))) != \
            (rec["vendor_id"], rec["truck_type_id"], city_norm(rec["origin_city"])):
        backfill_rate_estimated_costs(cur.get("vendor_id"), cur.get("truck_type_id"), card_origin_city(cur))
    refresh_history_costs()
    return _rate_get(rid)

@app.delete("/api/vendor-rates/{rid}")
def delete_rate(rid: int, request: Request):
    require_page_unlock(request, "rates")
    require_admin(request)
    if LOCAL_MODE:
        deleted_rate = next((r for r in _store["vendor_rates"] if r["id"] == rid), None)
        _store["vendor_rates"] = [r for r in _store["vendor_rates"] if r["id"] != rid]
        if deleted_rate:
            _zero_open_costs(deleted_rate)
        refresh_history_costs()
        return {"ok": True}
    deleted_rate = _rate_get(rid)
    db_x("UPDATE vendor_rates SET is_active=0 WHERE id=%s", (rid,))
    if deleted_rate:
        _zero_open_costs(deleted_rate)
    refresh_history_costs()
    return {"ok": True}

def refresh_history_costs_now():
    """Re-price every Delivered / Foul Trip trip (all dates) so the Estimated / Actual Cost saved on
    its requests follow the current rates, exactly as Cost Analysis shows them (a trip's Edit Cost
    still wins). Returns the trips re-priced."""
    try:
        return cost_trips("0000-00-00", "9999-12-31")["total_trips"]
    except Exception as e:
        print(f"[cost] refresh after rate change failed: {e}")
        return 0

_HIST_REFRESH = {"lock": threading.Lock(), "running": False, "again": False, "done": 0}

def refresh_history_costs(wait=False):
    """After a rate card, Fuel Surcharge or VAT change. Runs in the background so the save answers at
    once (Cost Analysis itself always prices live); changes made while it runs are picked up by one
    more pass. wait=True runs it here and returns the trips re-priced."""
    if wait:
        return refresh_history_costs_now()
    def worker():
        while True:
            refresh_history_costs_now()
            with _HIST_REFRESH["lock"]:
                _HIST_REFRESH["done"] += 1
                if not _HIST_REFRESH["again"]:
                    _HIST_REFRESH["running"] = False
                    return
                _HIST_REFRESH["again"] = False
    with _HIST_REFRESH["lock"]:
        if _HIST_REFRESH["running"]:
            _HIST_REFRESH["again"] = True
            return None
        _HIST_REFRESH["running"] = True
    threading.Thread(target=worker, daemon=True, name="cost-refresh").start()
    return None

def wait_history_refresh(timeout=60):
    """Tests: wait until the background re-pricing has finished."""
    end = time.time() + timeout
    while time.time() < end:
        with _HIST_REFRESH["lock"]:
            if not _HIST_REFRESH["running"]:
                return True
        time.sleep(0.05)
    return False

def convert_rate_cards_to_cities():
    """Rate cards moved from ports to cities (V56). Runs at start-up, idempotent:
      - a card with no city takes its ports' cities (a port with no city: its own name);
      - two current cards of the same vendor / truck type / origin city / destination city
        (e.g. two ports of one city): the most recently updated stays current; the others end
        yesterday (become historical), or are removed when they had not started yet.
    Returns (cities filled, duplicates retired)."""
    filled = 0
    if LOCAL_MODE:
        for r in _store["vendor_rates"]:
            if not r.get("origin_city") or not r.get("destination_city"):
                r["origin_city"] = r.get("origin_city") or port_city(r.get("origin_port_id"))
                r["destination_city"] = r.get("destination_city") or port_city(r.get("destination_port_id"))
                filled += 1
    else:
        try:
            for r in db_q("""SELECT id, origin_port_id, destination_port_id FROM vendor_rates
                    WHERE origin_city IS NULL OR origin_city='' OR destination_city IS NULL OR destination_city=''"""):
                db_x("UPDATE vendor_rates SET origin_city=%s, destination_city=%s WHERE id=%s",
                     (port_city(r.get("origin_port_id")) or None, port_city(r.get("destination_port_id")) or None, r["id"]))
                filled += 1
        except Exception:
            return 0, 0   # V56 not applied yet
    today = datetime.now(_GMT8).date()
    yday = (today - timedelta(days=1)).strftime("%Y-%m-%d")
    groups = {}
    for r in _rate_rows(current_only=1):
        k = (r.get("vendor_id"), r.get("truck_type_id"), city_norm(r["origin_city"]), city_norm(r["destination_city"]))
        groups.setdefault(k, []).append(r)
    retired = 0
    for k, rs in groups.items():
        if len(rs) < 2:
            continue
        keep = max(rs, key=lambda r: (str(r.get("updated_at") or r.get("created_at") or ""), r.get("id") or 0))
        for r in rs:
            if r is keep or not _ranges_overlap(r.get("effective_date"), r.get("expiry_date"),
                                                keep.get("effective_date"), keep.get("expiry_date")):
                continue
            retired += 1
            started = str(r.get("effective_date") or "")[:10] <= yday
            if LOCAL_MODE:
                for x in _store["vendor_rates"]:
                    if x["id"] == r["id"]:
                        if started: x["expiry_date"] = yday
                        else: x["is_active"] = False
            elif started:
                db_x("UPDATE vendor_rates SET expiry_date=%s WHERE id=%s", (yday, r["id"]))
            else:
                db_x("UPDATE vendor_rates SET is_active=0 WHERE id=%s", (r["id"],))
    return filled, retired

@app.on_event("startup")
def _startup_rate_cities():
    try:
        f, d = convert_rate_cards_to_cities()
        if f or d:
            print(f"[startup] rate cards: {f} given their cities, {d} duplicate(s) of a city route made historical")
    except Exception as e:
        print(f"[startup] rate card city conversion skipped: {e}")

def _zero_open_costs(card):
    """A rate card was deleted: open trips it priced lose their estimate (another card, if
    any, prices them again)."""
    oc = city_norm(card_origin_city(card))
    if LOCAL_MODE:
        for tr in _store["truck_requests"]:
            if tr.get("status_id") in (2, 3) and city_norm(port_city(tr.get("origin_port_id"))) == oc:
                truck = next((t for t in _store["trucks"] if t["id"] == tr.get("assigned_truck_id")), None) if tr.get("assigned_truck_id") else None
                if (tr.get("vendor_id") or (truck or {}).get("vendor_id")) == card.get("vendor_id") and \
                        (tr.get("truck_type_id") or (truck or {}).get("truck_type_id")) == card.get("truck_type_id"):
                    tr["estimated_cost"] = 0
                    tr["actual_cost"] = 0
    else:
        rows = db_q("""SELECT tr.id, tr.origin_port_id FROM truck_requests tr LEFT JOIN trucks tk ON tk.id=tr.assigned_truck_id
            WHERE tr.status_id IN (2,3) AND COALESCE(tr.vendor_id, tk.vendor_id)=%s AND COALESCE(tr.truck_type_id, tk.truck_type_id)=%s""",
            (card.get("vendor_id"), card.get("truck_type_id")))
        ids = [r["id"] for r in rows if city_norm(port_city(r.get("origin_port_id"))) == oc]
        if ids:
            db_x("UPDATE truck_requests SET estimated_cost=0, actual_cost=0 WHERE id IN %s", (ids,))
    backfill_rate_estimated_costs(card.get("vendor_id"), card.get("truck_type_id"), card_origin_city(card))

# --- Excel templates with drop-down lists (Rate Cards, Fuel Surcharge & VAT) ---------------

def _xlsx_table(title, cols, required, rows, lists=None, tips=None, widths=None, number_cols=(), date_cols=(), example=None):
    """An .xlsx with one data sheet: cols = [(key, header)], rows = [dict], lists = {key:
    [values]} (drop-down from a hidden Lists sheet), plus a 'How to fill in' sheet."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.worksheet.datavalidation import DataValidation
    from openpyxl.workbook.defined_name import DefinedName
    from openpyxl.utils import get_column_letter
    wb = Workbook()
    ws = wb.active
    ws.title = title
    head_fill, req_fill = PatternFill("solid", fgColor="1E40AF"), PatternFill("solid", fgColor="B91C1C")
    for c, (key, label) in enumerate(cols, start=1):
        cell = ws.cell(row=1, column=c, value=label)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = req_fill if key in required else head_fill
        cell.alignment = Alignment(vertical="center", wrap_text=True)
        ws.column_dimensions[get_column_letter(c)].width = (widths or {}).get(key, 18)
    ws.row_dimensions[1].height = 32
    ws.freeze_panes = "A2"
    for r, row in enumerate(rows, start=2):
        for c, (key, _l) in enumerate(cols, start=1):
            v = row.get(key)
            ws.cell(row=r, column=c, value=(None if v in (None, "") else v))
    last = max(BULK_XLSX_ROWS, len(rows) + 500) + 1
    col_of = {k: get_column_letter(i) for i, (k, _l) in enumerate(cols, start=1)}
    if lists:
        ls = wb.create_sheet("Lists")
        for i, (key, vals) in enumerate(lists.items(), start=1):
            label = dict(cols).get(key, key)
            ls.cell(row=1, column=i, value=label).font = Font(bold=True)
            for r, v in enumerate(vals, start=2):
                ls.cell(row=r, column=i, value=v)
            if not vals:
                continue
            col = get_column_letter(i)
            nm = "L_" + re.sub(r"[^A-Za-z0-9]", "", key)
            wb.defined_names[nm] = DefinedName(nm, attr_text=f"Lists!${col}$2:${col}${len(vals) + 1}")
            dv = DataValidation(type="list", formula1="=" + nm, allow_blank=True, showDropDown=False)
            dv.error, dv.errorTitle, dv.showErrorMessage = f"Pick a {label} from the list.", label, True
            dv.prompt, dv.promptTitle, dv.showInputMessage = "Choose from the list", label, True
            ws.add_data_validation(dv)
            dv.add(f"{col_of[key]}2:{col_of[key]}{last}")
        ls.sheet_state = "hidden"
    for key in number_cols:
        d = DataValidation(type="decimal", operator="greaterThanOrEqual", formula1="0", allow_blank=True)
        d.error, d.errorTitle, d.showErrorMessage = f"{dict(cols)[key]} must be a number (0 or more).", dict(cols)[key], True
        ws.add_data_validation(d)
        d.add(f"{col_of[key]}2:{col_of[key]}{last}")
    for key in date_cols:
        for r in range(2, last + 1):
            ws[f"{col_of[key]}{r}"].number_format = "yyyy-mm-dd"
    if tips:
        hs = wb.create_sheet("How to fill in")
        for r, t in enumerate(tips, start=1):
            hs.cell(row=r, column=1, value=t).font = Font(bold=(r == 1), size=13 if r == 1 else 11)
        hs.column_dimensions["A"].width = 140
    wb.active = 0
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()

def _xlsx_rows(content, cols, sheet_names):
    """Rows of an uploaded template: [(row number, {key: text})] by header label."""
    try:
        from openpyxl import load_workbook
        wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    except Exception:
        raise HTTPException(400, "Cannot read this file - upload the Excel template (.xlsx) downloaded from this page")
    want = {_norm_hdr(lbl): key for key, lbl in cols}
    want.update({_norm_hdr(key): key for key, _l in cols})
    try:
        sheets = list(wb.worksheets)
        for ws in sheets:
            _xl_full_sheet(ws)
        order = [w for w in sheets if str(w.title).strip().lower() in sheet_names] + \
                [w for w in sheets if str(w.title).strip().lower() not in sheet_names | {"lists", "how to fill in"}]
        for ws in order:
            raw = []
            for r in ws.iter_rows(values_only=True):
                raw.append([_bulk_cell_txt(v) for v in (r or ())])
                if len(raw) > 20001:
                    raise HTTPException(400, "Too many rows in the file (max 20,000)")
            if not raw:
                continue
            colmap = {}
            for i, h in enumerate(raw[0]):
                k = want.get(_norm_hdr(h))
                if k and k not in colmap:
                    colmap[k] = i
            if len(colmap) < 2:
                continue
            out = []
            for ln, r in enumerate(raw[1:], start=2):
                if not any(str(c).strip() for c in r):
                    continue
                out.append((ln, {k: (str(r[i]).strip() if i < len(r) and r[i] is not None else "") for k, i in colmap.items()}))
            return colmap, out
    finally:
        try:
            wb.close()
        except Exception:
            pass
    raise HTTPException(400, "Could not find the template columns - download the template from this page and fill it in")

def _xlsx_response(data, filename):
    return Response(data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})

async def _upload_bytes(file):
    content = await file.read()
    if not content:
        raise HTTPException(400, "The uploaded file is empty")
    if len(content) > 10 * 1024 * 1024:
        raise HTTPException(400, "The file is too large (max 10MB)")
    return content

# --- Rate card template / bulk upload ----------------------------------------------------

RATE_TPL_COLS = [("id", "Rate ID"), ("vendor", "Vendor"), ("truck_type", "Truck Type"), ("origin_city", "Origin City"),
                 ("destination_city", "Destination City"), ("rate_per_trip", "Rate/Trip (PHP)"),
                 ("additional_drop_rate", "Additional drop rate (PHP)"), ("foul_trip_pct", "Foul Trip %"),
                 ("valid_start", "Valid start date"), ("valid_end", "Valid end date")]
RATE_TPL_REQUIRED = {"vendor", "truck_type", "origin_city", "destination_city", "rate_per_trip", "valid_start"}
RATE_GROUPS = {"vendor": "vendor_name", "truck_type": "truck_type_name", "origin_city": "origin_city"}

def _rate_lists():
    if LOCAL_MODE:
        vs = [v["name"] for v in _store["vendors"] if v.get("is_active", True)]
        ts = [t["name"] for t in _store["truck_types"]]
    else:
        vs = [v["name"] for v in db_q("SELECT name FROM vendors WHERE is_active=1 ORDER BY name")]
        ts = [t["name"] for t in db_q("SELECT name FROM truck_types ORDER BY name")]
    cities = rate_city_list()
    return {"vendor": sorted(set(vs), key=str.lower), "truck_type": sorted(set(ts), key=str.lower),
            "origin_city": cities, "destination_city": cities}

def _sorted_for_group(rows, group_by):
    gk = RATE_GROUPS.get(group_by or "vendor", "vendor_name")
    return sorted(rows, key=lambda r: (str(r.get(gk) or "").lower(), str(r.get("vendor_name") or "").lower(),
                                       str(r.get("truck_type_name") or "").lower(), city_norm(r.get("origin_city")),
                                       city_norm(r.get("destination_city")), str(r.get("effective_date") or "")))

@app.get("/api/vendor-rates/template")
def rate_template(request: Request, group_by: str = "vendor", vendor_name: Optional[str] = None,
                  origin_city: Optional[str] = None, destination_city: Optional[str] = None,
                  truck_type_id: Optional[str] = None):
    """Every CURRENT rate card (Valid end date not passed; with the page's filters), sorted by
    the chosen group view, in an Excel template with drop-down lists - edit rows, add rows
    (blank Rate ID) and upload it back."""
    require_page_unlock(request, "rates")
    require_admin(request)
    rows = _sorted_for_group(_rate_rows(vendor_name, origin_city, destination_city, truck_type_id, None, 1), group_by)
    data = [{"id": r["id"], "vendor": r.get("vendor_name"), "truck_type": r.get("truck_type_name"),
             "origin_city": r.get("origin_city"), "destination_city": r.get("destination_city"),
             "rate_per_trip": float(r.get("rate_per_trip") or 0), "additional_drop_rate": float(r.get("default_rate") or 0),
             "foul_trip_pct": (float(r["foul_trip_pct"]) if r.get("foul_trip_pct") not in (None, "") else None),
             "valid_start": str(r.get("effective_date") or "")[:10], "valid_end": str(r.get("expiry_date") or "")[:10] or None}
            for r in rows]
    tips = ["How to fill in the Rate Card template", "",
            "1. Each row is one rate card. Rows with a Rate ID are existing cards - change any value to edit that card.",
            "2. To add a card, fill a new row and leave Rate ID blank.",
            "3. Vendor, Truck Type, Origin City and Destination City have drop-down lists (Master Library). Red headers are required.",
            "4. Rate/Trip is charged once per trip; Additional drop rate is added for every further destination port of the trip "
            "(the trip's drop 1 decides the card).",
            "5. Valid start date / Valid end date (YYYY-MM-DD) are matched against the trip's Arrived pickup date. Leave the end date "
            "blank for no end. Cards of the same vendor, truck type, origin city and destination city cannot overlap in dates: to change "
            "a rate from a date, set the current card's Valid end date and add a new row starting the next day.",
            "6. Upload the file on Rate Card Management > Bulk Upload. Every row is checked first; nothing is saved if a row has an error.",
            "", f"Only current rates are listed (historical rates are not). Grouped by: {group_by.replace('_', ' ')}."]
    out = _xlsx_table("Rates", RATE_TPL_COLS, RATE_TPL_REQUIRED, data, lists=_rate_lists(), tips=tips,
                      widths={"vendor": 24, "truck_type": 14, "origin_city": 22, "destination_city": 22, "id": 9,
                              "additional_drop_rate": 20, "rate_per_trip": 16},
                      number_cols=("rate_per_trip", "additional_drop_rate", "foul_trip_pct"),
                      date_cols=("valid_start", "valid_end"))
    return _xlsx_response(out, f"rate_cards_{group_by}_{datetime.now(_GMT8).strftime('%Y%m%d')}.xlsx")

def _name_to_id(name, rows):
    n = str(name or "").strip().lower()
    return next((r["id"] for r in rows if str(r.get("name") or "").strip().lower() == n), None)

@app.post("/api/vendor-rates/bulk")
async def rate_bulk(request: Request, file: UploadFile = File(...), apply: int = 0):
    """Check (apply=0) or save (apply=1) an uploaded Rate Card template: rows with a Rate ID
    edit that card, rows without add a card. Nothing is saved while any row has an error."""
    require_page_unlock(request, "rates")
    require_admin(request)
    content = await _upload_bytes(file)
    colmap, rows = _xlsx_rows(content, RATE_TPL_COLS, {"rates"})
    missing = [lbl for k, lbl in RATE_TPL_COLS if k in RATE_TPL_REQUIRED and k not in colmap]
    if missing:
        raise HTTPException(400, "Missing column(s): " + ", ".join(missing))
    if not rows:
        raise HTTPException(400, "The file has no rate rows")
    vendors_ = _store["vendors"] if LOCAL_MODE else db_q("SELECT id, name FROM vendors")
    tts_ = _store["truck_types"] if LOCAL_MODE else db_q("SELECT id, name FROM truck_types")
    existing = {r["id"]: r for r in _rate_rows()}
    results, recs, seen_ids = [], [], set()
    for ln, d in rows:
        try:
            rid = None
            if str(d.get("id") or "").strip():
                try:
                    rid = int(float(d["id"]))
                except ValueError:
                    raise HTTPException(400, f"Rate ID '{d['id']}' is not a number")
                if rid not in existing:
                    raise HTTPException(400, f"Rate ID {rid} is not a current rate card (deleted?) - clear the Rate ID to add it as a new card")
                if rid in seen_ids:
                    raise HTTPException(400, f"Rate ID {rid} is listed twice")
                seen_ids.add(rid)
            vid = _name_to_id(d.get("vendor"), vendors_)
            if str(d.get("vendor") or "").strip() and not vid:
                raise HTTPException(400, f"Unknown vendor: {d.get('vendor')}")
            tid = _name_to_id(d.get("truck_type"), tts_)
            if str(d.get("truck_type") or "").strip() and not tid:
                raise HTTPException(400, f"Unknown truck type: {d.get('truck_type')}")
            body = {"vendor_id": vid, "truck_type_id": tid, "origin_city": d.get("origin_city"),
                    "destination_city": d.get("destination_city"), "rate_per_trip": d.get("rate_per_trip"),
                    "additional_drop_rate": d.get("additional_drop_rate") or "0",
                    "foul_trip_pct": d.get("foul_trip_pct"), "effective_date": d.get("valid_start"),
                    "expiry_date": d.get("valid_end")}
            rec = _rate_clean(body, existing.get(rid) if rid else None)
            rec["id"] = rid
            if rid:
                cur = existing[rid]
                same = (cur.get("vendor_id") == rec["vendor_id"] and cur.get("truck_type_id") == rec["truck_type_id"]
                        and city_norm(cur.get("origin_city")) == city_norm(rec["origin_city"])
                        and city_norm(cur.get("destination_city")) == city_norm(rec["destination_city"])
                        and abs(float(cur.get("rate_per_trip") or 0) - rec["rate_per_trip"]) < 0.005
                        and abs(float(cur.get("default_rate") or 0) - rec["default_rate"]) < 0.005
                        and (cur.get("foul_trip_pct") in (None, "") and rec["foul_trip_pct"] is None
                             or (cur.get("foul_trip_pct") not in (None, "") and rec["foul_trip_pct"] is not None
                                 and abs(float(cur["foul_trip_pct"]) - rec["foul_trip_pct"]) < 0.005))
                        and str(cur.get("effective_date") or "")[:10] == rec["effective_date"]
                        and (str(cur.get("expiry_date") or "")[:10] or None) == rec["expiry_date"])
                action = "unchanged" if same else "update"
            else:
                action = "create"
            recs.append((ln, rec, action))
            results.append({"row": ln, "action": action, "rate_id": rid,
                            "summary": f"{rec['vendor_name']} · {d.get('truck_type')} · {rec['origin_city']} → {rec['destination_city']} · ₱{rec['rate_per_trip']:,.2f}"})
        except HTTPException as e:
            results.append({"row": ln, "action": "error", "error": str(e.detail)})
    # Valid dates may not overlap - checked on the state after the whole file is applied.
    final = {k: v for k, v in existing.items()}
    for ln, rec, action in recs:
        if rec["id"]:
            final[rec["id"]] = {**final[rec["id"]], **rec}
    pool = list(final.values()) + [dict(rec, id=f"row{ln}") for ln, rec, a in recs if not rec["id"]]
    for ln, rec, action in recs:
        me = rec["id"] or f"row{ln}"
        o = _rate_overlaps(dict(rec, id=me), skip_ids=(me,), others=pool)
        if o:
            res = next(x for x in results if x["row"] == ln)
            res["action"] = "error"
            oid = o.get("id")
            res["error"] = (f"Valid dates overlap row {str(oid)[3:]} of this file" if str(oid).startswith("row")
                            else "Valid dates " + _overlap_msg(o))
    errors = [r for r in results if r["action"] == "error"]
    summary = {"rows": len(results), "create": sum(1 for r in results if r["action"] == "create"),
               "update": sum(1 for r in results if r["action"] == "update"),
               "unchanged": sum(1 for r in results if r["action"] == "unchanged"), "errors": len(errors),
               "results": sorted(results, key=lambda r: r["row"]), "applied": False}
    if not apply or errors:
        return summary
    touched = set()
    for ln, rec, action in recs:
        if action == "unchanged":
            continue
        if rec["id"]:
            cur = existing[rec["id"]]
            touched.add((cur.get("vendor_id"), cur.get("truck_type_id"), card_origin_city(cur)))
        _rate_save(rec, rec["id"])
        touched.add((rec["vendor_id"], rec["truck_type_id"], rec["origin_city"]))
    for v, t, oc in touched:
        backfill_rate_estimated_costs(v, t, oc)
    if touched:
        refresh_history_costs()
    summary["applied"] = True
    return summary

# --- Fuel Surcharge % (per vendor and Origin City -> Destination City pair) and VAT % (per vendor) -----
# Both are matched on the trip's Arrived pickup date ("Arrived pickup start / end date" of a period).
# Fuel Surcharge: one % per vendor, rate-card city pair and period - every truck type of that pair.
# VAT: one % per period for the vendors ticked on it.

SUR_KINDS = {"fuel": "Fuel Surcharge", "vat": "VAT"}
START_LBL, END_LBL = "Arrived pickup start date", "Arrived pickup end date"

def _pct_val(v, label):
    if v is None or str(v).strip() == "":
        raise HTTPException(400, f"{label} is required (0 when none)")
    try:
        f = float(str(v).replace("%", "").strip())
    except ValueError:
        raise HTTPException(400, f"{label} must be a number")
    if f < 0 or f > 100:
        raise HTTPException(400, f"{label} must be between 0 and 100")
    return round(f, 2)

def _period_clean(body):
    start = _valid_date(body.get("valid_start"), START_LBL, required=True)
    end = _valid_date(body.get("valid_end"), END_LBL)
    if end and end < start:
        raise HTTPException(400, f"{END_LBL} cannot be before the {START_LBL}")
    return start, end

def _period_state(start, end, today=None):
    today = today or datetime.now(_GMT8).strftime("%Y-%m-%d")
    return {"current": start <= today and (not end or today <= end), "historical": bool(end and end < today)}

def _vendor_list():
    vs = _store["vendors"] if LOCAL_MODE else db_q("SELECT id, name, is_active FROM vendors ORDER BY name")
    return sorted([{"id": v["id"], "name": v["name"], "is_active": v.get("is_active", True) not in (0, False, "0")} for v in vs],
                  key=lambda v: str(v["name"]).lower())

def _vendor_name_map():
    return {v["id"]: v["name"] for v in _vendor_list()}

# ---- VAT % ---------------------------------------------------------------------------------

def _ids_of(v):
    out = []
    for x in str(v or "").replace(";", ",").split(","):
        x = x.strip()
        if x.isdigit():
            out.append(int(x))
    return sorted(set(out))

def _vat_rows():
    if LOCAL_MODE:
        rows = [dict(r) for r in _store.setdefault("rate_surcharges", []) if (r.get("kind") or "fuel") == "vat"]
    else:
        try:
            rows = [row2d(r) for r in db_q("SELECT * FROM rate_surcharges WHERE kind='vat' ORDER BY valid_start DESC, id DESC")]
        except Exception:   # V56 / V57 not applied yet
            rows = []
    vl = _vendor_list()
    names = {v["id"]: v["name"] for v in vl}
    active = {v["id"] for v in vl if v["is_active"]}
    for r in rows:
        r["kind"] = "vat"
        p = r.get("pct")
        r["pct"] = float(p if p is not None else (r.get("vat_pct") or 0))
        r["valid_start"] = str(r.get("valid_start") or "")[:10]
        r["valid_end"] = str(r.get("valid_end") or "")[:10] or None
        # all_vendor_ids prices the trips (a vendor removed from the Master Library keeps its VAT on
        # past trips); vendor_ids / vendor_names are the current Master Library vendors shown and edited.
        r["all_vendor_ids"] = _ids_of(r.get("vendor_ids"))
        r["vendor_ids"] = [i for i in r["all_vendor_ids"] if i in active]
        r["vendor_names"] = [names[i] for i in r["vendor_ids"]]
    rows.sort(key=lambda r: (r["valid_start"], r.get("id") or 0), reverse=True)
    return rows

_SURCHARGE_CACHE = {"at": 0.0, "vat": [], "fuel": []}

def _sur_cache():
    now = time.time()
    if now - _SURCHARGE_CACHE["at"] > 5:
        _SURCHARGE_CACHE["vat"], _SURCHARGE_CACHE["fuel"], _SURCHARGE_CACHE["at"] = _vat_rows(), _fuel_rows(), now
    return _SURCHARGE_CACHE

def _in_period(d, r):
    return bool(d) and r["valid_start"] <= d and (not r["valid_end"] or d <= r["valid_end"])

def vat_for(vendor_id, ref_date):
    """VAT % of a vendor on a date (the trip's Arrived pickup date); 0 when no period covers it."""
    d = str(ref_date or "")[:10]
    for r in _sur_cache()["vat"]:
        if vendor_id in r["all_vendor_ids"] and _in_period(d, r):
            return float(r["pct"] or 0)
    return 0.0

def fuel_for(vendor_id, origin_city, dest_city, ref_date):
    """Fuel Surcharge % of a vendor's Origin City -> Destination City pair on a date (any truck type)."""
    d, oc, dc = str(ref_date or "")[:10], city_norm(origin_city), city_norm(dest_city)
    for r in _sur_cache()["fuel"]:
        if r["vendor_id"] == vendor_id and r["o"] == oc and r["d"] == dc and _in_period(d, r):
            return float(r["pct"] or 0)
    return 0.0

def surcharge_for(ref_date, vendor_id=None, origin_city=None, dest_city=None):
    """(fuel surcharge %, VAT %) of a trip: its vendor, its rate card's city pair and its date."""
    return fuel_for(vendor_id, origin_city, dest_city, ref_date), vat_for(vendor_id, ref_date)

def _vat_clean(body):
    pct = body.get("pct")
    if pct is None or str(pct).strip() == "":
        pct = body.get("vat_pct")
    pct = _pct_val(pct, "VAT %")
    start, end = _period_clean(body)
    vids = body.get("vendor_ids")
    vids = _ids_of(",".join(str(x) for x in vids) if isinstance(vids, (list, tuple)) else vids)
    known = {v["id"] for v in _vendor_list() if v["is_active"]}
    bad = [i for i in vids if i not in known]
    if bad:
        raise HTTPException(400, f"Unknown or removed vendor id(s): {', '.join(map(str, bad))} - pick vendors from the Master Library")
    if not vids:
        raise HTTPException(400, "Select at least one vendor for this VAT %")
    return {"kind": "vat", "pct": pct, "valid_start": start, "valid_end": end, "vendor_ids": vids}

def _vat_keep_removed(rec, cur):
    """Vendors removed from the Master Library stay on the period they were on (not shown or
    editable), so their past trips keep the VAT."""
    cur = cur or {}
    hidden = [i for i in cur.get("all_vendor_ids") or [] if i not in (cur.get("vendor_ids") or [])]
    return dict(rec, vendor_ids=sorted(set(rec["vendor_ids"]) | set(hidden))) if hidden else rec

def _vat_overlap(rec, pool, me=None):
    """A vendor cannot be on two VAT periods that overlap."""
    for o in pool:
        if me is not None and o.get("id") == me:
            continue
        shared = set(o.get("vendor_ids") or []) & set(rec["vendor_ids"])
        if shared and _ranges_overlap(o.get("valid_start"), o.get("valid_end"), rec["valid_start"], rec["valid_end"]):
            return o, sorted(shared)
    return None, []

def _vat_overlap_msg(o, shared):
    names = _vendor_name_map()
    return (f"overlaps the VAT period {o.get('valid_start')} to {o.get('valid_end') or 'no end date'} ({o.get('pct')}%) for "
            f"{', '.join(names.get(i, str(i)) for i in shared)} - set that period's {END_LBL} first or untick the vendor")

def _vat_save(rec, sid=None, who=""):
    _SURCHARGE_CACHE["at"] = 0
    vtxt = ",".join(str(i) for i in rec["vendor_ids"])
    if LOCAL_MODE:
        lst = _store.setdefault("rate_surcharges", [])
        full = dict(rec, vendor_ids=vtxt, fuel_surcharge_pct=0, vat_pct=rec["pct"])
        if sid:
            for r in lst:
                if r["id"] == sid:
                    r.update(full, updated_by=who, updated_at=nows())
                    return sid
            raise HTTPException(404, "Not found")
        sid = max((r["id"] for r in lst), default=0) + 1
        lst.append(dict(full, id=sid, created_by=who, updated_by=who, created_at=nows(), updated_at=nows()))
        return sid
    if sid:
        db_x("""UPDATE rate_surcharges SET pct=%s, vat_pct=%s, vendor_ids=%s, valid_start=%s, valid_end=%s,
            updated_by=%s, updated_at=%s WHERE id=%s AND kind='vat'""",
             (rec["pct"], rec["pct"], vtxt, rec["valid_start"], rec["valid_end"], who, nows(), sid))
        return sid
    return db_i("""INSERT INTO rate_surcharges (kind, pct, fuel_surcharge_pct, vat_pct, vendor_ids, valid_start, valid_end,
        created_by, updated_by, created_at, updated_at) VALUES ('vat',%s,0,%s,%s,%s,%s,%s,%s,%s,%s)""",
        (rec["pct"], rec["pct"], vtxt, rec["valid_start"], rec["valid_end"], who, who, nows(), nows()))

@app.get("/api/vat-rates")
def list_vat(request: Request):
    """VAT % periods (latest Arrived pickup start date first) with the vendors each applies to."""
    require_page_unlock(request, "rates")
    get_user(request)
    rows = _vat_rows()
    for r in rows:
        r.update(_period_state(r["valid_start"], r["valid_end"]))
        r["updated_at"] = to_gmt8(r.get("updated_at")) if r.get("updated_at") else None
    return rows

@app.post("/api/vat-rates")
async def create_vat(request: Request):
    require_page_unlock(request, "rates")
    u = require_admin(request)
    rec = _vat_clean(await request.json())
    o, sh = _vat_overlap(rec, _vat_rows())
    if o:
        raise HTTPException(400, "This period " + _vat_overlap_msg(o, sh))
    sid = _vat_save(rec, None, (u or {}).get("email", ""))
    refresh_history_costs()
    return {"ok": True, "id": sid}

@app.put("/api/vat-rates/{sid}")
async def update_vat(sid: int, request: Request):
    require_page_unlock(request, "rates")
    u = require_admin(request)
    pool = _vat_rows()
    if not any(r.get("id") == sid for r in pool):
        raise HTTPException(404, "Not found")
    rec = _vat_clean(await request.json())
    o, sh = _vat_overlap(rec, pool, sid)
    if o:
        raise HTTPException(400, "This period " + _vat_overlap_msg(o, sh))
    _vat_save(_vat_keep_removed(rec, next(r for r in pool if r.get("id") == sid)), sid, (u or {}).get("email", ""))
    refresh_history_costs()
    return {"ok": True, "id": sid}

@app.delete("/api/vat-rates/{sid}")
def delete_vat(sid: int, request: Request):
    require_page_unlock(request, "rates")
    require_admin(request)
    _SURCHARGE_CACHE["at"] = 0
    if LOCAL_MODE:
        _store["rate_surcharges"] = [r for r in _store.setdefault("rate_surcharges", []) if not (r["id"] == sid and r.get("kind") == "vat")]
    else:
        db_x("DELETE FROM rate_surcharges WHERE id=%s AND kind='vat'", (sid,))
    refresh_history_costs()
    return {"ok": True}

VAT_TPL_COLS = [("id", "ID"), ("pct", "VAT %"), ("vendors", "Vendors"), ("valid_start", START_LBL), ("valid_end", END_LBL)]

def _xlsx_add_list_sheet(content, title, head, rows):
    """Adds a plain reference sheet (e.g. the vendor names) to a template made by _xlsx_table."""
    from openpyxl import load_workbook
    data = content.getvalue() if hasattr(content, "getvalue") else content
    wb = load_workbook(io.BytesIO(data))
    ws = wb.create_sheet(title)
    ws.append(head)
    for r in rows:
        ws.append(r)
    ws.column_dimensions["A"].width = 36
    buf = io.BytesIO(); wb.save(buf)
    return buf.getvalue()

@app.get("/api/vat-rates/template")
def vat_template(request: Request):
    """Current and upcoming VAT periods (historical ones are left out)."""
    require_page_unlock(request, "rates")
    require_admin(request)
    today = datetime.now(_GMT8).strftime("%Y-%m-%d")
    data = [{"id": r["id"], "pct": r["pct"], "vendors": ", ".join(r["vendor_names"]), "valid_start": r["valid_start"],
             "valid_end": r["valid_end"]} for r in _vat_rows() if not (r["valid_end"] and r["valid_end"] < today)]
    tips = ["How to fill in the VAT % template", "",
            "The template lists the current (and upcoming) VAT periods only; historical periods are left out and stay as they are.", "",
            "1. Each row is one VAT period: VAT % and the Vendors it applies to (vendor names separated by commas, or ALL for every active vendor - see the Vendors sheet).",
            "2. Rows with an ID are existing periods - change a value to edit it. Add a period on a new row with a blank ID.",
            f"3. {START_LBL} (YYYY-MM-DD) is required; {END_LBL} is optional - leave it blank for no end. Both are matched against each trip's Arrived pickup date.",
            "4. A vendor cannot be on two VAT periods that overlap: set the current period's end date first, then add the new one.",
            "5. VAT % is charged on Rate/Trip + Additional drops + Fuel Surcharge.",
            "6. Upload on Rate Card Management > VAT > Bulk Upload. Nothing is saved while any row has an error."]
    out = _xlsx_table("VAT", VAT_TPL_COLS, {"pct", "vendors", "valid_start"}, data, tips=tips,
                      widths={"id": 8, "vendors": 48}, number_cols=("pct",), date_cols=("valid_start", "valid_end"))
    out = _xlsx_add_list_sheet(out, "Vendors", ["Vendor"], [[v["name"]] for v in _vendor_list() if v["is_active"]])
    return _xlsx_response(out, f"vat_{today.replace('-', '')}.xlsx")

def _vendor_ids_from_text(txt):
    vs = _vendor_list()
    t = str(txt or "").strip()
    if not t:
        raise HTTPException(400, "Vendors is required (vendor names separated by commas, or ALL)")
    if t.upper() == "ALL":
        return [v["id"] for v in vs if v["is_active"]]
    by = {str(v["name"]).strip().lower(): v["id"] for v in vs}
    ids, bad = [], []
    for part in [p.strip() for p in t.replace(";", ",").split(",") if p.strip()]:
        vid = by.get(part.lower())
        if vid:
            ids.append(vid)
        else:
            bad.append(part)
    if bad:
        raise HTTPException(400, f"Unknown vendor(s): {', '.join(bad)}")
    return sorted(set(ids))

def _bulk_finish(results, recs, apply, save):
    errors = [r for r in results if r["action"] == "error"]
    summary = {"rows": len(results), "create": sum(1 for r in results if r["action"] == "create"),
               "update": sum(1 for r in results if r["action"] == "update"),
               "unchanged": sum(1 for r in results if r["action"] == "unchanged"), "errors": len(errors),
               "results": sorted(results, key=lambda r: r["row"]), "applied": False}
    if not apply or errors:
        return summary
    for ln, key, rec, a in recs:
        if a != "unchanged":
            save(rec, key)
    if summary["create"] or summary["update"]:
        refresh_history_costs()
    summary["applied"] = True
    return summary

@app.post("/api/vat-rates/bulk")
async def vat_bulk(request: Request, file: UploadFile = File(...), apply: int = 0):
    require_page_unlock(request, "rates")
    u = require_admin(request)
    content = await _upload_bytes(file)
    colmap, rows = _xlsx_rows(content, VAT_TPL_COLS, {"vat"})
    missing = [lbl for k, lbl in VAT_TPL_COLS if k in ("pct", "vendors", "valid_start") and k not in colmap]
    if missing:
        raise HTTPException(400, "Missing column(s): " + ", ".join(missing))
    if not rows:
        raise HTTPException(400, "The file has no rows")
    existing = {r["id"]: r for r in _vat_rows()}
    names = _vendor_name_map()
    results, recs, seen = [], [], set()
    for ln, d in rows:
        try:
            sid = None
            if str(d.get("id") or "").strip():
                try:
                    sid = int(float(d["id"]))
                except ValueError:
                    raise HTTPException(400, f"ID '{d['id']}' is not a number")
                if sid not in existing:
                    raise HTTPException(400, f"ID {sid} does not exist (deleted?) - clear the ID to add it as a new period")
                if sid in seen:
                    raise HTTPException(400, f"ID {sid} is listed twice")
                seen.add(sid)
            rec = _vat_clean(dict(d, vendor_ids=_vendor_ids_from_text(d.get("vendors"))))
            cur = existing.get(sid) or {}
            same = sid and all(str(cur.get(k) or "") == str(rec[k] or "") for k in ("valid_start", "valid_end")) and \
                abs(float(cur.get("pct") or 0) - rec["pct"]) < 0.005 and cur.get("vendor_ids") == rec["vendor_ids"]
            action = "unchanged" if same else ("update" if sid else "create")
            recs.append((ln, sid, rec, action))
            results.append({"row": ln, "action": action, "id": sid,
                            "summary": f"VAT {rec['pct']}% · {len(rec['vendor_ids'])} vendor(s): "
                                       f"{', '.join(names.get(i, str(i)) for i in rec['vendor_ids'])[:120]} · "
                                       f"{rec['valid_start']} to {rec['valid_end'] or 'no end'}"})
        except HTTPException as e:
            results.append({"row": ln, "action": "error", "error": str(e.detail)})
    final = dict(existing)
    for ln, sid, rec, a in recs:
        if sid:
            final[sid] = dict(final[sid], **rec)
    pool = list(final.values()) + [dict(rec, id=f"row{ln}") for ln, sid, rec, a in recs if not sid]
    for ln, sid, rec, a in recs:
        o, sh = _vat_overlap(rec, pool, sid or f"row{ln}")
        if o:
            res = next(x for x in results if x["row"] == ln)
            res["action"] = "error"
            res["error"] = (f"Dates overlap row {str(o['id'])[3:]} of this file for {', '.join(names.get(i, str(i)) for i in sh)}"
                            if str(o.get("id")).startswith("row") else "Dates " + _vat_overlap_msg(o, sh))
    who = (u or {}).get("email", "")
    return _bulk_finish(results, recs, apply,
                        lambda rec, sid: _vat_save(_vat_keep_removed(rec, existing.get(sid)) if sid else rec, sid, who))

# ---- Fuel Surcharge % ------------------------------------------------------------------------

def _fuel_rows(vendor_id=None):
    if LOCAL_MODE:
        rows = [dict(r) for r in _store.setdefault("fuel_surcharges", [])]
    else:
        try:
            rows = [row2d(r) for r in (db_q("SELECT * FROM fuel_surcharges WHERE vendor_id=%s", (vendor_id,)) if vendor_id
                                       else db_q("SELECT * FROM fuel_surcharges"))]
        except Exception:   # V59 not applied yet
            rows = []
    out = []
    for r in rows:
        if vendor_id and r.get("vendor_id") != vendor_id:
            continue
        r["pct"] = float(r.get("pct") or 0)
        r["valid_start"] = str(r.get("valid_start") or "")[:10]
        r["valid_end"] = str(r.get("valid_end") or "")[:10] or None
        r["o"], r["d"] = city_norm(r.get("origin_city")), city_norm(r.get("destination_city"))
        r["pair"] = r["o"] + "|" + r["d"]
        out.append(r)
    out.sort(key=lambda r: (r["valid_start"], r.get("id") or 0), reverse=True)
    return out

def _fuel_pairs(vendor_id, entries=None):
    """Origin City -> Destination City pairs of a vendor's rate cards (not expired), plus any pair
    that already has a Fuel Surcharge %."""
    pairs = {}
    for c in _rate_rows(vendor_id=str(vendor_id), current_only=1):
        o, d = card_origin_city(c), card_dest_city(c)
        k = city_norm(o) + "|" + city_norm(d)
        if city_norm(o) and city_norm(d) and k not in pairs:
            pairs[k] = {"key": k, "origin_city": o, "destination_city": d, "on_rate_card": True}
    for e in entries if entries is not None else _fuel_rows(vendor_id):
        if e["pair"] not in pairs:
            pairs[e["pair"]] = {"key": e["pair"], "origin_city": e.get("origin_city"), "destination_city": e.get("destination_city"),
                                "on_rate_card": False}
    return sorted(pairs.values(), key=lambda p: (str(p["origin_city"]).lower(), str(p["destination_city"]).lower()))

def _fuel_periods(entries):
    """Rows of the Fuel Surcharge table: one per Arrived pickup start / end date period."""
    per = {}
    for e in entries:
        k = (e["valid_start"], e["valid_end"] or "")
        p = per.setdefault(k, {"valid_start": e["valid_start"], "valid_end": e["valid_end"], "values": {},
                               "updated_by": None, "updated_at": None})
        p["values"][e["pair"]] = e["pct"]
        ua = str(e.get("updated_at") or "")
        if ua and ua >= str(p["updated_at"] or ""):
            p["updated_at"], p["updated_by"] = ua, e.get("updated_by")
    out = sorted(per.values(), key=lambda p: p["valid_start"], reverse=True)
    for p in out:
        p.update(_period_state(p["valid_start"], p["valid_end"]))
        p["updated_at"] = to_gmt8(p["updated_at"]) if p["updated_at"] else None
    return out

def _vendor_or_404(vendor_id):
    v = next((x for x in _vendor_list() if x["id"] == vendor_id), None)
    if not v:
        raise HTTPException(404, "Vendor not found")
    return v

@app.get("/api/fuel-surcharges")
def list_fuel(request: Request, vendor_id: int):
    """Fuel Surcharge table of a vendor: columns = its Origin City -> Destination City pairs, rows =
    Arrived pickup start / end date periods, cells = %. Applies to every truck type of the pair."""
    require_page_unlock(request, "rates")
    get_user(request)
    v = _vendor_or_404(vendor_id)
    entries = _fuel_rows(vendor_id)
    return {"vendor": v, "pairs": _fuel_pairs(vendor_id, entries), "periods": _fuel_periods(entries)}

def _fuel_overlap(vendor_id, pair, start, end, pool, skip_ids=()):
    for e in pool:
        if e["vendor_id"] == vendor_id and e["pair"] == pair and e.get("id") not in skip_ids and \
                _ranges_overlap(e["valid_start"], e["valid_end"], start, end):
            return e
    return None

def _fuel_apply(vendor_id, old_start, start, end, values, pairs, who, pool=None, check=True):
    """Replace a vendor's period (the one starting old_start; None = a new period) with start / end
    and values {pair key: % or None}. Returns the error message, or None when saved."""
    pool = pool if pool is not None else _fuel_rows(vendor_id)
    mine = [e for e in pool if e["vendor_id"] == vendor_id and old_start and e["valid_start"] == old_start]
    if old_start and not mine:
        return f"The period starting {old_start} no longer exists - reload the page"
    skip = {e.get("id") for e in mine}
    plabel = {p["key"]: f"{p['origin_city']} → {p['destination_city']}" for p in pairs}
    for k, pct in (values.items() if check else ()):
        if pct is None:
            continue
        o = _fuel_overlap(vendor_id, k, start, end, pool, skip)
        if o:
            return (f"{plabel.get(k, k)}: the period overlaps {o['valid_start']} to {o['valid_end'] or 'no end date'} "
                    f"({o['pct']}%) - set that period's {END_LBL} first")
    clash = next((e for e in pool if e["vendor_id"] == vendor_id and e["valid_start"] == start and e.get("id") not in skip), None)
    if clash and check:
        return f"A period starting {start} already exists - edit that row instead"
    _SURCHARGE_CACHE["at"] = 0
    pinfo = {p["key"]: p for p in pairs}
    now = nows()
    if LOCAL_MODE:
        lst = [e for e in _store.setdefault("fuel_surcharges", []) if e.get("id") not in skip]
        _store["fuel_surcharges"] = lst
        nid_ = max((e["id"] for e in lst), default=0)
        for k, pct in values.items():
            if pct is None:
                continue
            nid_ += 1
            lst.append({"id": nid_, "vendor_id": vendor_id, "origin_city": pinfo[k]["origin_city"], "destination_city": pinfo[k]["destination_city"],
                        "pct": pct, "valid_start": start, "valid_end": end, "created_by": who, "updated_by": who,
                        "created_at": now, "updated_at": now})
        return None
    if skip:
        db_x("DELETE FROM fuel_surcharges WHERE id IN %s", (tuple(skip),))
    for k, pct in values.items():
        if pct is None:
            continue
        db_i("""INSERT INTO fuel_surcharges (vendor_id, origin_city, destination_city, pct, valid_start, valid_end,
            created_by, updated_by, created_at, updated_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
             (vendor_id, pinfo[k]["origin_city"], pinfo[k]["destination_city"], pct, start, end, who, who, now, now))
    return None

def _fuel_values(raw, pairs):
    keys = {p["key"] for p in pairs}
    out = {}
    for k, v in (raw or {}).items():
        if k not in keys:
            raise HTTPException(400, f"Unknown Origin City -> Destination City pair '{k}' for this vendor")
        out[k] = None if v is None or str(v).strip() == "" else _pct_val(v, "Fuel Surcharge %")
    return out

@app.put("/api/fuel-surcharges/period")
async def save_fuel_period(request: Request):
    """Save one row of a vendor's Fuel Surcharge table: {vendor_id, old_start (blank = new row),
    valid_start, valid_end, values: {pair key: %}} - a blank % removes that pair from the period."""
    require_page_unlock(request, "rates")
    u = require_admin(request)
    body = await request.json()
    try:
        vid = int(body.get("vendor_id"))
    except (TypeError, ValueError):
        raise HTTPException(400, "vendor_id is required")
    _vendor_or_404(vid)
    start, end = _period_clean(body)
    entries = _fuel_rows(vid)
    pairs = _fuel_pairs(vid, entries)
    values = _fuel_values(body.get("values"), pairs)
    old = str(body.get("old_start") or "")[:10] or None
    if old:   # pairs not sent keep their % of the row
        for e in entries:
            if e["valid_start"] == old and e["pair"] not in values:
                values[e["pair"]] = e["pct"]
    if not any(v is not None for v in values.values()):
        raise HTTPException(400, "Enter the Fuel Surcharge % for at least one Origin City -> Destination City pair")
    err = _fuel_apply(vid, old, start, end, values, pairs, (u or {}).get("email", ""), entries)
    if err:
        raise HTTPException(400, err)
    refresh_history_costs()
    return {"ok": True}

@app.delete("/api/fuel-surcharges/period")
def delete_fuel_period(request: Request, vendor_id: int, valid_start: str):
    require_page_unlock(request, "rates")
    require_admin(request)
    ids = {e.get("id") for e in _fuel_rows(vendor_id) if e["valid_start"] == str(valid_start)[:10]}
    if not ids:
        raise HTTPException(404, "Not found")
    _SURCHARGE_CACHE["at"] = 0
    if LOCAL_MODE:
        _store["fuel_surcharges"] = [e for e in _store.setdefault("fuel_surcharges", []) if e.get("id") not in ids]
    else:
        db_x("DELETE FROM fuel_surcharges WHERE id IN %s", (tuple(ids),))
    refresh_history_costs()
    return {"ok": True}

FUEL_TPL_FIXED = [("vendor", "Vendor"), ("valid_start", START_LBL), ("valid_end", END_LBL)]
PAIR_SEP = " → "

@app.get("/api/fuel-surcharges/template")
def fuel_template(request: Request, vendor_id: Optional[int] = None):
    """Wide template like the page: Vendor, Arrived pickup start / end date, then one column per
    Origin City -> Destination City pair. Current and upcoming periods only."""
    require_page_unlock(request, "rates")
    require_admin(request)
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter
    today = datetime.now(_GMT8).strftime("%Y-%m-%d")
    vendors = [_vendor_or_404(vendor_id)] if vendor_id else [v for v in _vendor_list() if v["is_active"]]
    blocks, cols = [], {}
    for v in vendors:
        entries = _fuel_rows(v["id"])
        pairs = _fuel_pairs(v["id"], entries)
        if not pairs:
            continue
        for p in pairs:
            cols.setdefault(p["key"], f"{p['origin_city']}{PAIR_SEP}{p['destination_city']}")
        per = [p for p in _fuel_periods(entries) if not p["historical"]]
        blocks.append((v, pairs, per))
    keys = sorted(cols, key=lambda k: cols[k].lower())
    wb = Workbook(); ws = wb.active; ws.title = "Fuel Surcharge"
    head = [lbl for k, lbl in FUEL_TPL_FIXED] + [cols[k] for k in keys]
    ws.append(head)
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF"); c.fill = PatternFill("solid", fgColor="1E40AF")
        c.alignment = Alignment(wrap_text=True, vertical="center")
    for v, pairs, per in blocks:
        mine = {p["key"] for p in pairs}
        for p in per:
            ws.append([v["name"], p["valid_start"], p["valid_end"] or ""] +
                      [p["values"].get(k, "") if k in mine else "" for k in keys])
        if not per:   # a starter row to fill in
            ws.append([v["name"], "", ""] + ["" for k in keys])
    ws.freeze_panes = "D2"
    ws.column_dimensions["A"].width = 26; ws.column_dimensions["B"].width = 22; ws.column_dimensions["C"].width = 22
    for i in range(4, len(head) + 1):
        ws.column_dimensions[get_column_letter(i)].width = 20
    tips = wb.create_sheet("How to fill in")
    for line in ["How to fill in the Fuel Surcharge template", "",
                 "The template lists the current (and upcoming) periods only; historical periods are left out and stay as they are.", "",
                 "1. Each row is one vendor's period. Columns after the dates are the Origin City → Destination City pairs from Rate Card Management.",
                 "2. Type the Fuel Surcharge % for each of that vendor's pairs (blank = no Fuel Surcharge for that pair in the period). It applies to every truck type of the pair.",
                 f"3. {START_LBL} (YYYY-MM-DD) is required; {END_LBL} is optional - leave it blank for no end. Both are matched against each trip's Arrived pickup date.",
                 f"4. A row whose vendor and {START_LBL} match an existing period edits that period; any other row adds a period.",
                 "5. Periods of the same vendor and pair cannot overlap: end the current period first, then add the new one.",
                 "6. Fuel Surcharge % is charged on Rate/Trip + Additional drops. Upload on Rate Card Management > Fuel Surcharge > Bulk Upload."]:
        tips.append([line])
    tips.column_dimensions["A"].width = 130
    buf = io.BytesIO(); wb.save(buf)
    tag = vendors[0]["name"] if vendor_id else "all_vendors"
    tag = "".join(ch if ch.isalnum() else "_" for ch in tag)[:30]
    return _xlsx_response(buf.getvalue(), f"fuel_surcharge_{tag}_{today.replace('-', '')}.xlsx")

@app.post("/api/fuel-surcharges/bulk")
async def fuel_bulk(request: Request, file: UploadFile = File(...), apply: int = 0):
    require_page_unlock(request, "rates")
    u = require_admin(request)
    content = await _upload_bytes(file)
    from openpyxl import load_workbook
    try:
        wb = load_workbook(io.BytesIO(content), data_only=True)
    except Exception:
        raise HTTPException(400, "This is not an Excel (.xlsx) file - use Download Template")
    ws = wb["Fuel Surcharge"] if "Fuel Surcharge" in wb.sheetnames else wb.worksheets[0]
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        raise HTTPException(400, "The file has no rows")
    head = [str(h or "").strip() for h in rows[0]]
    low = [h.lower() for h in head]
    idx = {}
    for k, lbl in FUEL_TPL_FIXED:
        alts = {lbl.lower(), {"valid_start": "valid start date", "valid_end": "valid end date"}.get(k, lbl.lower())}
        i = next((j for j, h in enumerate(low) if h in alts), None)
        if i is None and k != "valid_end":
            raise HTTPException(400, f"Missing column: {lbl}")
        idx[k] = i
    pair_cols = []
    for j, h in enumerate(head):
        if j in idx.values() or not h:
            continue
        sep = "→" if "→" in h else ("->" if "->" in h else None)
        if not sep:
            continue
        o, d = [x.strip() for x in h.split(sep, 1)]
        pair_cols.append((j, city_norm(o) + "|" + city_norm(d), h))
    vendors = {str(v["name"]).strip().lower(): v for v in _vendor_list()}
    def cell(r, j):
        return None if j is None or j >= len(r) else r[j]
    def dtxt(v):
        if v is None or str(v).strip() == "":
            return ""
        return v.strftime("%Y-%m-%d") if hasattr(v, "strftime") else str(v).strip()[:10]
    results, recs, pool_by_v, pairs_by_v, seen = [], [], {}, {}, set()
    for n, r in enumerate(rows[1:], start=2):
        if not any(x not in (None, "") for x in r):
            continue
        try:
            vname = str(cell(r, idx["vendor"]) or "").strip()
            v = vendors.get(vname.lower())
            if not v:
                raise HTTPException(400, f"Vendor '{vname}' not found" if vname else "Vendor is required")
            start, end = _period_clean({"valid_start": dtxt(cell(r, idx["valid_start"])), "valid_end": dtxt(cell(r, idx.get("valid_end")))})
            if (v["id"], start) in seen:
                raise HTTPException(400, f"{v['name']}: the period starting {start} is listed twice")
            seen.add((v["id"], start))
            if v["id"] not in pool_by_v:
                pool_by_v[v["id"]] = _fuel_rows(v["id"])
                pairs_by_v[v["id"]] = _fuel_pairs(v["id"], pool_by_v[v["id"]])
            keys = {p["key"] for p in pairs_by_v[v["id"]]}
            values = {}
            for j, k, h in pair_cols:
                raw = cell(r, j)
                if k not in keys:
                    if raw not in (None, ""):
                        raise HTTPException(400, f"{h} is not a route of {v['name']} in Rate Card Management - leave it blank")
                    continue
                values[k] = None if raw is None or str(raw).strip() == "" else _pct_val(raw, f"Fuel Surcharge % ({h})")
            cur = [e for e in pool_by_v[v["id"]] if e["valid_start"] == start]
            old = start if cur else None
            if not any(x is not None for x in values.values()):
                raise HTTPException(400, "Enter the Fuel Surcharge % for at least one Origin City -> Destination City pair")
            same = bool(cur) and (cur[0]["valid_end"] or None) == end and \
                {e["pair"]: e["pct"] for e in cur} == {k: x for k, x in values.items() if x is not None}
            action = "unchanged" if same else ("update" if cur else "create")
            filled = sum(1 for x in values.values() if x is not None)
            recs.append((n, (v["id"], old), {"vendor_id": v["id"], "start": start, "end": end, "values": values}, action))
            results.append({"row": n, "action": action,
                            "summary": f"{v['name']} · {start} to {end or 'no end'} · {filled} route(s) with a %"})
        except HTTPException as e:
            results.append({"row": n, "action": "error", "error": str(e.detail)})
    # overlap check against the saved periods and the other rows of this file
    for n, key, rec, a in recs:
        vid = key[0]
        replaced = {k2[1] for n2, k2, r2, a2 in recs if k2[0] == vid and k2[1]}
        pool = [e for e in pool_by_v[vid] if e["valid_start"] not in replaced]
        for n2, key2, rec2, a2 in recs:
            if n2 != n and key2[0] == vid:
                pool += [{"vendor_id": vid, "pair": k, "valid_start": rec2["start"], "valid_end": rec2["end"], "pct": x, "id": f"row{n2}"}
                         for k, x in rec2["values"].items() if x is not None]
        for k, x in rec["values"].items():
            if x is None:
                continue
            o = _fuel_overlap(vid, k, rec["start"], rec["end"], pool)
            if o:
                res = next(x_ for x_ in results if x_["row"] == n)
                res["action"] = "error"
                lbl = next((h for j, kk, h in pair_cols if kk == k), k)
                res["error"] = (f"{lbl}: dates overlap row {str(o['id'])[3:]} of this file" if str(o.get("id")).startswith("row")
                                else f"{lbl}: dates overlap the period {o['valid_start']} to {o['valid_end'] or 'no end date'} ({o['pct']}%) - set its {END_LBL} first")
                break
    who = (u or {}).get("email", "")
    def save(rec, key):
        vid, old = key
        # the whole file was checked above (rows may end a period and start the next one)
        _fuel_apply(vid, old, rec["start"], rec["end"], dict(rec["values"]), pairs_by_v[vid], who, _fuel_rows(vid), check=False)
    recs.sort(key=lambda x: 0 if x[1][1] else 1)   # edits first, then new periods
    return _bulk_finish(results, recs, apply, save)

# --- Trip costs: Edit Cost per trip (Rate/Trip and Additional drops of the trip) -----------

def _trip_cost_row(base):
    if LOCAL_MODE:
        return dict(_store.setdefault("trip_costs", {}).get(base) or {}) or None
    try:
        return db_1("SELECT * FROM trip_costs WHERE trip_base=%s", (base,))
    except Exception:
        return None

def _trip_cost_rows(bases):
    bases = [b for b in bases if b]
    if not bases:
        return {}
    if LOCAL_MODE:
        tc = _store.setdefault("trip_costs", {})
        return {b: dict(tc[b]) for b in bases if b in tc}
    try:
        return {r["trip_base"]: r for r in db_q("SELECT * FROM trip_costs WHERE trip_base IN %s", (bases,))}
    except Exception:
        return {}

@app.put("/api/trips/{base}/cost")
async def edit_trip_cost(base: str, request: Request):
    """Edit Cost of a trip: Rate/Trip and Additional drops (PHP) of the trip, and its Foul Trip
    Cost when it has Foul Trip requests. A blank value goes back to the rate card (Foul Trip:
    Rate x Foul Trip % x count). Fuel Surcharge and VAT are worked out on top."""
    require_page_unlock(request, "cost")
    u = require_admin(request)
    body = await request.json()
    rows = [r for r in (_rows_for_base(base) or []) if r.get("status_id") in (4, 7)]
    if not rows:
        raise HTTPException(404, "No Delivered or Foul Trip requests on this trip")
    vals = {}
    for k, label in (("rate_per_trip", "Rate/Trip"), ("additional_drop_amount", "Additional drops"),
                     ("foul_trip_cost", "Foul Trip Cost")):
        v = body.get(k)
        vals[k] = None if v is None or str(v).strip() == "" else _money(v, label)
    if "foul_trip_cost" not in body:   # older callers: leave the trip's Foul Trip Cost as it is
        vals["foul_trip_cost"] = (_trip_cost_row(base) or {}).get("foul_trip_cost")
    elif vals["foul_trip_cost"] is not None and not any(r.get("status_id") == 7 for r in rows):
        raise HTTPException(400, "This trip has no Foul Trip request - there is no Foul Trip Cost to edit")
    who, when = (u or {}).get("email", ""), nows()
    if LOCAL_MODE:
        _store.setdefault("trip_costs", {})[base] = {"trip_base": base, "rate_per_trip": vals["rate_per_trip"],
            "additional_drop_amount": vals["additional_drop_amount"], "foul_trip_cost": vals["foul_trip_cost"],
            "updated_by": who, "updated_at": when}
    else:
        db_x("""INSERT INTO trip_costs (trip_base, rate_per_trip, additional_drop_amount, foul_trip_cost, updated_by, updated_at)
            VALUES (%s,%s,%s,%s,%s,%s) ON DUPLICATE KEY UPDATE rate_per_trip=VALUES(rate_per_trip),
            additional_drop_amount=VALUES(additional_drop_amount), foul_trip_cost=VALUES(foul_trip_cost),
            updated_by=VALUES(updated_by), updated_at=VALUES(updated_at)""",
             (base, vals["rate_per_trip"], vals["additional_drop_amount"], vals["foul_trip_cost"], who, when))
    ids = [r["id"] for r in rows]
    if LOCAL_MODE:
        for x in _store["truck_requests"]:
            if x["id"] in ids:
                x["cost_updated_by"], x["cost_updated_at"] = who, when
    else:
        db_x("UPDATE truck_requests SET cost_updated_by=%s, cost_updated_at=%s WHERE id IN %s", (who, when, ids))
    return {"ok": True, "trip_id": base, **vals}

# --- Cost Analysis: one row per trip ------------------------------------------------------

def _cost_candidates():
    """Delivered requests and approved Foul Trips, with the names Cost Analysis shows."""
    if LOCAL_MODE:
        out = []
        for r in _store["truck_requests"]:
            if r.get("status_id") not in (4, 7):
                continue
            if r.get("status_id") == 7 and not (r.get("foul_trip_approved_by") or ""):
                continue
            x = row2d(r)
            truck = next((t for t in _store["trucks"] if t["id"] == r.get("assigned_truck_id")), None) if r.get("assigned_truck_id") else None
            x["v_id"] = r.get("vendor_id") or (truck or {}).get("vendor_id")
            x["tt_id"] = r.get("truck_type_id") or (truck or {}).get("truck_type_id")
            x["vendor_name"] = next((v["name"] for v in _store["vendors"] if v["id"] == x["v_id"]), "")
            x["truck_type_name"] = next((t["name"] for t in _store["truck_types"] if t["id"] == x["tt_id"]), "")
            x["account_name"] = next((a["name"] for a in _store["accounts"] if a["id"] == r.get("account_id")), "")
            x["department_name"] = next((d["name"] for d in _store["departments"] if d["id"] == r.get("department_id")), "")
            x["origin_port_name"] = next((p["name"] for p in _store["ports"] if p["id"] == r.get("origin_port_id")), "")
            x["destination_port_name"] = next((p["name"] for p in _store["ports"] if p["id"] == r.get("destination_port_id")), "")
            x["packaging_type_name"] = next((p["name"] for p in _store["packaging_types"] if p["id"] == r.get("packaging_type_id")), "")
            x["status_name"] = "Delivered" if r.get("status_id") == 4 else "Foul Trip"
            out.append(x)
        return out
    rows = db_q("""SELECT tr.id, tr.request_number, tr.trip_id, tr.drop_sequence, tr.status_id, tr.origin_port_id,
        tr.destination_port_id, tr.account_id, tr.department_id, tr.international_mawb, tr.domestic_mawb, tr.fid,
        tr.quantity, tr.arrived_pickup_datetime, tr.final_call_datetime, tr.call_datetime, tr.booking_date,
        tr.end_unloading_datetime, tr.foul_trip_date, tr.foul_trip_count, tr.foul_trip_reason, tr.estimated_cost,
        tr.actual_cost, tr.cost_updated_by, tr.cost_updated_at, tr.assigned_truck_id,
        COALESCE(tr.vendor_id, tk.vendor_id) AS v_id, COALESCE(tr.truck_type_id, tk.truck_type_id) AS tt_id,
        COALESCE(v.name, '') AS vendor_name, COALESCE(tt.name, '') AS truck_type_name, a.name AS account_name,
        d.name AS department_name, po.name AS origin_port_name, pd.name AS destination_port_name,
        pt.name AS packaging_type_name, ts.name AS status_name
        FROM truck_requests tr LEFT JOIN trucks tk ON tk.id=tr.assigned_truck_id
        LEFT JOIN vendors v ON v.id=COALESCE(tr.vendor_id, tk.vendor_id)
        LEFT JOIN truck_types tt ON tt.id=COALESCE(tr.truck_type_id, tk.truck_type_id)
        LEFT JOIN accounts a ON a.id=tr.account_id LEFT JOIN departments d ON d.id=tr.department_id
        LEFT JOIN ports po ON po.id=tr.origin_port_id LEFT JOIN ports pd ON pd.id=tr.destination_port_id
        LEFT JOIN packaging_types pt ON pt.id=tr.packaging_type_id LEFT JOIN truck_statuses ts ON ts.id=tr.status_id
        WHERE tr.status_id IN (4,7) AND (tr.status_id<>7 OR (tr.foul_trip_approved_by IS NOT NULL AND tr.foul_trip_approved_by<>''))""")
    return [row2d(r) for r in rows]

def _trip_cost(base, members, ov, cache):
    """Cost of one trip from its rate card (or the trip's Edit Cost), plus Fuel Surcharge and
    VAT valid on its Arrived pickup date and the Foul Trip Cost of its foul trip requests."""
    ms = sorted(members, key=lambda m: (m.get("drop_sequence") is None, m.get("drop_sequence") or 0, m.get("id") or 0))
    priced, card = [], None
    for m in ms:
        c, share, basis = price_request(m, m.get("v_id"), m.get("tt_id"), None, cache)
        card = card or c
        priced.append((m, c, share if c else 0.0, basis if c else "No rate card"))
    arrived = sorted(str(m.get("arrived_pickup_datetime"))[:10] for m in ms if m.get("arrived_pickup_datetime"))
    trip_date = arrived[0] if arrived else (sorted(str(m.get("foul_trip_date"))[:10] for m in ms if m.get("foul_trip_date"))
                                           or [trip_price_date(ms[0], _trip_members(base, cache))])[0]
    dlv = [p for p in priced if p[0].get("status_id") == 4]
    rate_card_part = sum(p[2] for p in dlv if p[3] == "Rate/Trip")
    add_list = [p for p in dlv if p[3] == "Additional drop"]
    add_card_part = sum(p[2] for p in add_list)
    ov = ov or {}
    rate_part = float(ov["rate_per_trip"]) if ov.get("rate_per_trip") is not None else rate_card_part
    add_part = float(ov["additional_drop_amount"]) if ov.get("additional_drop_amount") is not None else add_card_part
    trip_vendor = next((m.get("v_id") for m in ms if m.get("v_id")), None)
    fuel_pct, vat_pct = surcharge_for(trip_date, trip_vendor, card_origin_city(card) if card else None,
                                      card_dest_city(card) if card else None)
    fuel = round((rate_part + add_part) * fuel_pct / 100, 2)
    vat = round((rate_part + add_part + fuel) * vat_pct / 100, 2)
    foul_card = round(sum(foul_fuel_costs(p[1], p[2], 7, p[0].get("foul_trip_count"))[0] for p in priced if p[0].get("status_id") == 7), 2)
    foul_edited = ov.get("foul_trip_cost") is not None and any(p[0].get("status_id") == 7 for p in priced)
    foul = round(float(ov["foul_trip_cost"]), 2) if foul_edited else foul_card
    foul_count = sum(_foul_count(p[0].get("foul_trip_count")) for p in priced if p[0].get("status_id") == 7)
    # Each request's Estimated / Actual Cost carries its share (Actual follows the Edit Cost).
    for m, c, share, basis in priced:
        if not c and not ov:
            continue
        est = share
        if m.get("status_id") != 4:
            act = 0.0
        elif basis == "Rate/Trip":
            act = rate_part
        elif basis == "Additional drop":
            tot = add_card_part
            act = round(add_part * (share / tot if tot else 1.0 / len(add_list)), 2)
        else:
            act = 0.0
        if abs(float(m.get("estimated_cost") or 0) - est) > 0.004 or abs(float(m.get("actual_cost") or 0) - act) > 0.004:
            m["estimated_cost"], m["actual_cost"] = est, act
            if LOCAL_MODE:
                src = next((x for x in _store["truck_requests"] if x["id"] == m["id"]), None)
                if src:
                    src["estimated_cost"], src["actual_cost"] = est, act
            else:
                db_x("UPDATE truck_requests SET estimated_cost=%s, actual_cost=%s WHERE id=%s", (est, act, m["id"]))
    dest_cities = list(dict.fromkeys(port_city(m.get("destination_port_id")) for m in ms if m.get("destination_port_id")))
    origin_cities = list(dict.fromkeys(port_city(m.get("origin_port_id")) for m in ms if m.get("origin_port_id")))
    n_dlv, n_foul = len(dlv), len(priced) - len(dlv)
    return {
        "trip_id": base, "trip_date": trip_date, "arrived_pickup_date": arrived[0] if arrived else None,
        "status_name": "Delivered" if not n_foul else ("Foul Trip" if not n_dlv else f"Delivered {n_dlv} + Foul Trip {n_foul}"),
        "delivered_count": n_dlv, "foul_count": n_foul, "request_count": len(ms),
        "vendor_id": next((m.get("v_id") for m in ms if m.get("v_id")), None),
        "vendor_name": next((m.get("vendor_name") for m in ms if m.get("vendor_name")), ""),
        "truck_type_id": next((m.get("tt_id") for m in ms if m.get("tt_id")), None),
        "truck_type_name": next((m.get("truck_type_name") for m in ms if m.get("truck_type_name")), ""),
        "origin_city": " / ".join(origin_cities), "destination_cities": dest_cities,
        "destination_city": dest_cities[0] if len(dest_cities) == 1 else " + ".join(dest_cities),
        "multi_city": len(dest_cities) > 1,
        "destination_port_count": len({m.get("destination_port_id") for m in ms if m.get("destination_port_id")}),
        "accounts": list(dict.fromkeys(m.get("account_name") for m in ms if m.get("account_name"))),
        "departments": list(dict.fromkeys(m.get("department_name") for m in ms if m.get("department_name"))),
        "rate_card_id": (card or {}).get("id"), "has_rate_card": bool(card),
        "card_rate_per_trip": float((card or {}).get("rate_per_trip") or 0),
        "card_additional_drop_rate": float((card or {}).get("default_rate") or 0),
        "rate_per_trip": round(rate_part, 2), "rate_per_trip_card": round(rate_card_part, 2),
        "additional_drop_count": len(add_list), "additional_drop_amount": round(add_part, 2),
        "additional_drop_amount_card": round(add_card_part, 2),
        "rate_edited": ov.get("rate_per_trip") is not None, "additional_edited": ov.get("additional_drop_amount") is not None,
        "fuel_surcharge_pct": fuel_pct, "fuel_surcharge_cost": fuel, "vat_pct": vat_pct, "vat_cost": vat,
        "foul_trip_cost": foul, "foul_trip_cost_card": foul_card, "foul_edited": foul_edited,
        "foul_trip_count": foul_count, "total_cost": round(rate_part + add_part + fuel + vat + foul, 2),
        "cost_updated_by": ov.get("updated_by") or next((m.get("cost_updated_by") for m in ms if m.get("cost_updated_by")), None),
        "cost_updated_at": to_gmt8(ov.get("updated_at")) if ov.get("updated_at") else None,
        "requests": [{"id": m.get("id"), "request_number": m.get("request_number"), "trip_id": m.get("trip_id"),
                      "drop_sequence": m.get("drop_sequence"), "status_id": m.get("status_id"),
                      "status_name": "Delivered" if m.get("status_id") == 4 else "Foul Trip",
                      "account_name": m.get("account_name") or "", "department_name": m.get("department_name") or "",
                      "origin_port_name": m.get("origin_port_name") or "", "origin_city": port_city(m.get("origin_port_id")),
                      "destination_port_name": m.get("destination_port_name") or "",
                      "destination_city": port_city(m.get("destination_port_id")),
                      "international_mawb": m.get("international_mawb") or "", "domestic_mawb": m.get("domestic_mawb") or "",
                      "fid": m.get("fid") or "", "packaging_type_name": m.get("packaging_type_name") or "",
                      "quantity": m.get("quantity"), "rate_basis": basis, "rate_amount": round(share, 2),
                      "actual_cost": m.get("actual_cost"),
                      "arrived_pickup_datetime": to_gmt8(m.get("arrived_pickup_datetime")) if m.get("arrived_pickup_datetime") else None,
                      "delivered_date": str(m.get("end_unloading_datetime") or "")[:10] or None,
                      "foul_trip_date": str(m.get("foul_trip_date") or "")[:10] or None,
                      "foul_trip_count": m.get("foul_trip_count"), "foul_trip_reason": m.get("foul_trip_reason")}
                     for m, c, share, basis in priced]}

def _split_equal(total, n):
    """total split equally over n requests, to the centavo (the first ones take any remainder)."""
    if n <= 0:
        return []
    cents = int(round(float(total or 0) * 100))
    base, rem = divmod(cents, n)
    return [(base + (1 if i < rem else 0)) / 100 for i in range(n)]

COST_SPLIT_KEYS = ("rate_per_trip", "additional_drop_amount", "fuel_surcharge_cost", "vat_cost", "foul_trip_cost", "total_cost")

def _id_tokens(text):
    """Trip IDs / Request #s typed in the search box: separated by commas, spaces, semicolons or new lines."""
    import re as _re
    return [t for t in (x.strip().lower() for x in _re.split(r"[\s,;]+", str(text or ""))) if t]

def cost_trips(date_from, date_to, account_id=None, department_id=None, origin_city=None, destination_city=None,
               vendor_id=None, status_id=None, truck_type_id=None, mawb=None, ids=None,
               origin_port_id=None, destination_port_id=None):
    """Cost Analysis: one row per truck request (rows), each with an equal share of its trip's cost
    (Rate/Trip, Additional drops, Fuel Surcharge, VAT, Foul Trip Cost). ids = Trip IDs / Request #s
    (several at once); with ids the date range is optional."""
    accs, deps, vens, sts_, tts_ = (_id_list(account_id), _id_list(department_id), _id_list(vendor_id),
                                    _id_list(status_id), _id_list(truck_type_id))
    ocs = {city_norm(c) for c in str(origin_city or "").split("|") if city_norm(c)}
    dcs = {city_norm(c) for c in str(destination_city or "").split("|") if city_norm(c)}
    ops, dps = _id_list(origin_port_id), _id_list(destination_port_id)
    toks = set(_id_tokens(ids))
    use_dates = bool(date_from and date_to) or not toks
    groups = {}
    for r in _cost_candidates():
        groups.setdefault(trip_base(r.get("trip_id")) or f"req-{r['id']}", []).append(r)
    ovs = _trip_cost_rows(list(groups))
    cache, trips, rows = {}, [], []
    for base, ms in groups.items():
        if toks:
            trip_hit = base.lower() in toks
            req_hit = {m["id"] for m in ms if str(m.get("request_number") or "").lower() in toks
                       or str(m.get("trip_id") or "").lower() in toks}
            if not trip_hit and not req_hit:
                continue
        t = _trip_cost(base, ms, ovs.get(base), cache)
        if use_dates and not ((date_from or "") <= (t["trip_date"] or "") <= (date_to or "9999-12-31")):
            continue
        if vens and t["vendor_id"] not in vens: continue
        if tts_ and t["truck_type_id"] not in tts_: continue
        by_id = {m["id"]: m for m in ms}
        n = len(t["requests"])
        shares = {k: _split_equal(t[k], n) for k in COST_SPLIT_KEYS}
        mine = []
        for i, rq in enumerate(t["requests"]):
            m = by_id.get(rq["id"]) or {}
            if toks and not trip_hit and rq["id"] not in req_hit: continue
            if accs and m.get("account_id") not in accs: continue
            if deps and m.get("department_id") not in deps: continue
            if sts_ and m.get("status_id") not in sts_: continue
            if ops and m.get("origin_port_id") not in ops: continue
            if dps and m.get("destination_port_id") not in dps: continue
            if ocs and city_norm(rq["origin_city"]) not in ocs: continue
            if dcs and city_norm(rq["destination_city"]) not in dcs: continue
            if mawb and mawb.lower() not in ((m.get("international_mawb") or "") + " " + (m.get("domestic_mawb") or "")).lower():
                continue
            row = {"trip_id": base, "request_trip_id": rq.get("trip_id") or "", "request_id": rq["id"],
                   "request_number": rq.get("request_number") or "", "drop_sequence": rq.get("drop_sequence"),
                   "trip_date": t["trip_date"], "arrived_pickup_date": t["arrived_pickup_date"],
                   "status_id": rq.get("status_id"), "status_name": rq.get("status_name"),
                   "vendor_id": t["vendor_id"], "vendor_name": t["vendor_name"], "truck_type_name": t["truck_type_name"],
                   "origin_city": rq.get("origin_city") or "", "origin_port_name": rq.get("origin_port_name") or "",
                   "destination_city": rq.get("destination_city") or "", "destination_port_name": rq.get("destination_port_name") or "",
                   "fid": rq.get("fid") or "", "international_mawb": rq.get("international_mawb") or "",
                   "domestic_mawb": rq.get("domestic_mawb") or "", "quantity": rq.get("quantity"),
                   "account_name": rq.get("account_name") or "", "department_name": rq.get("department_name") or "",
                   "foul_trip_count": _foul_count(rq.get("foul_trip_count")) if rq.get("status_id") == 7 else 0,
                   "trip_request_count": n, "has_rate_card": t["has_rate_card"], "multi_city": t["multi_city"],
                   "fuel_surcharge_pct": t["fuel_surcharge_pct"], "vat_pct": t["vat_pct"],
                   "rate_edited": t["rate_edited"], "additional_edited": t["additional_edited"], "foul_edited": t["foul_edited"],
                   "cost_updated_by": t["cost_updated_by"], "cost_updated_at": t["cost_updated_at"]}
            for k in COST_SPLIT_KEYS:
                row[k] = shares[k][i] if i < len(shares[k]) else 0.0
            mine.append(row)
        if not mine:
            continue
        trips.append(t)
        rows.extend(mine)
    trips.sort(key=lambda t: (t["trip_date"] or "", t["trip_id"]), reverse=True)
    rows.sort(key=lambda r: (r["drop_sequence"] if r["drop_sequence"] is not None else 99, r["request_number"]))
    rows.sort(key=lambda r: (r["trip_date"] or "", r["trip_id"]), reverse=True)   # newest trips first, drops in order
    tot = lambda k: round(sum(r[k] for r in rows), 2)
    shown_trips = {r["trip_id"] for r in rows}
    vend = {}
    for t in trips:
        v = vend.setdefault(t["vendor_name"] or "Unassigned vendor", {"vendor_name": t["vendor_name"] or "Unassigned vendor",
                                                                    "trips": 0, "delivered": 0, "foul_trip": 0, "total_cost": 0.0})
        v["trips"] += 1
        v["delivered"] += 1 if t["delivered_count"] else 0
        v["foul_trip"] += 1 if t["foul_count"] else 0
    for r in rows:
        v = vend[r["vendor_name"] or "Unassigned vendor"]
        v["total_cost"] = round(v["total_cost"] + r["total_cost"], 2)
    for v in vend.values():
        v["pct"] = round(v["trips"] / len(trips) * 100, 1) if trips else 0
    not_found = []
    if toks:
        found = {r["trip_id"].lower() for r in rows} | {r["request_number"].lower() for r in rows} | \
                {r["request_trip_id"].lower() for r in rows}
        not_found = sorted(t for t in toks if t not in found)
    return {"total_trips": len(shown_trips), "delivered_trips": sum(1 for t in trips if t["delivered_count"]),
            "foul_trips": sum(1 for t in trips if t["foul_count"]),
            "total_requests": len(rows), "total_foul_trip_count": sum(r["foul_trip_count"] for r in rows),
            "total_rate_per_trip": tot("rate_per_trip"), "total_additional_drop": tot("additional_drop_amount"),
            "total_fuel_surcharge_cost": tot("fuel_surcharge_cost"), "total_vat_cost": tot("vat_cost"),
            "total_foul_trip_cost": tot("foul_trip_cost"), "total_cost": tot("total_cost"),
            "vendor_summary": sorted(vend.values(), key=lambda v: -v["trips"]), "trips": trips, "rows": rows,
            "not_found": not_found}

# ---------------------------------------------------------------------------
# Vendor Evaluations (Lead Time Performance)
# ---------------------------------------------------------------------------

def _fmt_duration(start_str, end_str):
    if not start_str or not end_str: return None
    try:
        s = parse_dt(str(start_str))
        e = parse_dt(str(end_str))
        if not s or not e: return None
        diff = (e - s).total_seconds()
        if diff < 0: return None
        hours = int(diff // 3600)
        minutes = int((diff % 3600) // 60)
        return f"{hours}:{minutes:02d}"
    except:
        return None

@app.get("/api/vendor-evaluations")
def list_evals(request: Request, vendor_id: Optional[int] = None, date_from: Optional[str] = None,
    date_to: Optional[str] = None, search: Optional[str] = None, truck_type_id: Optional[int] = None,
    origin_port_id: Optional[int] = None, destination_port_id: Optional[int] = None,
    account_id: Optional[int] = None, department_id: Optional[int] = None,
    mawb: Optional[str] = None, plate: Optional[str] = None):
    require_page_unlock(request, "evaluation")
    get_user(request)
    if LOCAL_MODE:
        reqs = _store["truck_requests"]
        results = []
        for r in reqs:
            if r.get("status_id") != 4: continue
            if not r.get("assigned_truck_id"): continue
            truck = next((t for t in _store["trucks"] if t["id"] == r.get("assigned_truck_id")), None)
            if not truck: continue
            if mawb:
                m = mawb.lower()
                if m not in ((r.get("international_mawb") or "") + " " + (r.get("domestic_mawb") or "")).lower(): continue
            if vendor_id and truck.get("vendor_id") != vendor_id: continue
            if plate and plate.lower() not in (truck.get("plate_number") or "").lower(): continue
            if truck_type_id and truck.get("truck_type_id") != truck_type_id and r.get("truck_type_id") != truck_type_id: continue
            if origin_port_id and r.get("origin_port_id") != origin_port_id: continue
            if destination_port_id and r.get("destination_port_id") != destination_port_id: continue
            if account_id and r.get("account_id") != account_id: continue
            if department_id and r.get("department_id") != department_id: continue
            fc = str(r.get("final_call_datetime") or r.get("call_datetime") or "")[:10]
            if date_from and fc < date_from: continue
            if date_to and fc > date_to: continue
            if search:
                rn = str(r.get("request_number", "")).lower()
                if search.lower() not in rn: continue
            vname = next((v["name"] for v in _store["vendors"] if v["id"] == truck.get("vendor_id")), "")
            ttn = next((t["name"] for t in _store["truck_types"] if t["id"] == r.get("truck_type_id")), "")
            if not ttn: ttn = next((t["name"] for t in _store["truck_types"] if t["id"] == truck.get("truck_type_id")), "")
            oname = next((p["name"] for p in _store["ports"] if p["id"] == r.get("origin_port_id")), "")
            dname = next((p["name"] for p in _store["ports"] if p["id"] == r.get("destination_port_id")), "")
            acct_name = next((a["name"] for a in _store["accounts"] if a["id"] == r.get("account_id")), "")
            dept_name = next((d["name"] for d in _store["departments"] if d["id"] == r.get("department_id")), "")
            trip_id = None
            if r.get("assigned_truck_id") and r.get("status_id") in (2, 3, 4, 5, 7):
                truck_reqs = [x for x in _store["truck_requests"] if x.get("assigned_truck_id") == r["assigned_truck_id"]]
                trip_id = resolve_trip_id(r, truck_reqs)
            sn = next((s["name"] for s in _store["truck_statuses"] if s["id"] == r.get("status_id")), "")
            sc = next((s["color"] for s in _store["truck_statuses"] if s["id"] == r.get("status_id")), "")
            results.append({"id": r["id"], "request_number": r.get("request_number", ""),
                "trip_id": trip_id, "drop_sequence": r.get("drop_sequence"),
                "international_mawb": r.get("international_mawb") or "",
                "domestic_mawb": r.get("domestic_mawb") or "",
                "account_name": acct_name, "department_name": dept_name,
                "origin_port_name": oname, "destination_port_name": dname,
                "truck_type_name": ttn, "plate_number": truck.get("plate_number") or "", "vendor_name": vname,
                "booking_date": r.get("booking_date"), "status_name": sn, "status_color": sc,
                "pickup_datetime": r.get("pickup_datetime"),
                "call_datetime": r.get("call_datetime"),
                "final_call_datetime": r.get("final_call_datetime"),
                "end_unloading_datetime": r.get("end_unloading_datetime"),
                "delivered_date": (r.get("end_unloading_datetime") or "")[:10],
                "lt_customs_to_arrival": _fmt_duration(r.get("customs_cleared_datetime"), r.get("arrived_pickup_datetime")),
                "lt_pickup_to_arrival": _fmt_duration(r.get("call_datetime"), r.get("arrived_pickup_datetime")),
                "lt_arrival_to_start_load": _fmt_duration(r.get("arrived_pickup_datetime"), r.get("start_loading_datetime")),
                "lt_start_load_to_end_load": _fmt_duration(r.get("start_loading_datetime"), r.get("end_loading_datetime")),
                "lt_end_load_to_arrived_dest": _fmt_duration(r.get("end_loading_datetime"), r.get("arrived_dest_datetime")),
                "lt_arrived_dest_to_start_unload": _fmt_duration(r.get("arrived_dest_datetime"), r.get("start_unloading_datetime")),
                "lt_start_unload_to_end_unload": _fmt_duration(r.get("start_unloading_datetime"), r.get("end_unloading_datetime")),
                "lt_full_leg": _fmt_duration(r.get("arrived_pickup_datetime"), r.get("end_unloading_datetime")),
            })
        coords = get_port_coords_map()
        add_distances_to_requests(results, coords)
        return results
    wh = ["tr.assigned_truck_id IS NOT NULL", "tr.status_id = 4"]
    pa = []
    if vendor_id: wh.append("tk.vendor_id=%s"); pa.append(vendor_id)
    if truck_type_id: wh.append("(tr.truck_type_id=%s OR tk.truck_type_id=%s)"); pa.extend([truck_type_id, truck_type_id])
    if origin_port_id: wh.append("tr.origin_port_id=%s"); pa.append(origin_port_id)
    if destination_port_id: wh.append("tr.destination_port_id=%s"); pa.append(destination_port_id)
    if account_id: wh.append("tr.account_id=%s"); pa.append(account_id)
    if department_id: wh.append("tr.department_id=%s"); pa.append(department_id)
    if mawb: wh.append("(tr.international_mawb LIKE %s OR tr.domestic_mawb LIKE %s)"); pa.extend([f"%{mawb}%", f"%{mawb}%"])
    if plate: wh.append("tk.plate_number LIKE %s"); pa.append(f"%{plate}%")
    if search: wh.append("tr.request_number LIKE %s"); pa.append(f"%{search}%")
    if date_from: wh.append("DATE(COALESCE(tr.final_call_datetime, tr.call_datetime))>=%s"); pa.append(date_from)
    if date_to: wh.append("DATE(COALESCE(tr.final_call_datetime, tr.call_datetime))<=%s"); pa.append(date_to)
    ws = " AND ".join(wh)
    rows = db_q(f"""SELECT tr.id, tr.request_number, tr.drop_sequence, tr.booking_date, tr.pickup_datetime, tr.call_datetime,
        tr.final_call_datetime, tr.trip_id,
        tr.international_mawb, tr.domestic_mawb,
        tr.status_id, ts.name as status_name, ts.color as status_color,
        a.name as account_name, d.name as department_name,
        po.name as origin_port_name, pd.name as destination_port_name,
        COALESCE(tt.name, ttt.name) as truck_type_name, tk.plate_number, v.name as vendor_name,
        tr.customs_cleared_datetime, tr.arrived_pickup_datetime, tr.start_loading_datetime,
        tr.end_loading_datetime, tr.arrived_dest_datetime, tr.start_unloading_datetime, tr.end_unloading_datetime,
        tr.assigned_truck_id
        FROM truck_requests tr LEFT JOIN truck_statuses ts ON tr.status_id=ts.id
        LEFT JOIN accounts a ON tr.account_id=a.id LEFT JOIN departments d ON tr.department_id=d.id
        LEFT JOIN ports po ON tr.origin_port_id=po.id LEFT JOIN ports pd ON tr.destination_port_id=pd.id
        LEFT JOIN trucks tk ON tr.assigned_truck_id=tk.id LEFT JOIN vendors v ON tk.vendor_id=v.id
        LEFT JOIN truck_types tt ON tr.truck_type_id=tt.id LEFT JOIN truck_types ttt ON tk.truck_type_id=ttt.id
        WHERE {ws} ORDER BY tr.created_at DESC""", tuple(pa))
    for row in rows:
        if row.get("assigned_truck_id") and row.get("status_id") in (2, 3, 4, 5, 7):
            truck_reqs = db_q("""SELECT id, request_number, status_id, drop_sequence, trip_id,
                account_id, assigned_truck_id FROM truck_requests WHERE assigned_truck_id=%s""",
                (row["assigned_truck_id"],))
            row["trip_id"] = resolve_trip_id(row, truck_reqs)
        else:
            row["trip_id"] = row.get("trip_id") or None
        row["lt_customs_to_arrival"] = _fmt_duration(row.get("customs_cleared_datetime"), row.get("arrived_pickup_datetime"))
        row["lt_pickup_to_arrival"] = _fmt_duration(row.get("call_datetime"), row.get("arrived_pickup_datetime"))
        row["lt_arrival_to_start_load"] = _fmt_duration(row.get("arrived_pickup_datetime"), row.get("start_loading_datetime"))
        row["lt_start_load_to_end_load"] = _fmt_duration(row.get("start_loading_datetime"), row.get("end_loading_datetime"))
        row["lt_end_load_to_arrived_dest"] = _fmt_duration(row.get("end_loading_datetime"), row.get("arrived_dest_datetime"))
        row["lt_arrived_dest_to_start_unload"] = _fmt_duration(row.get("arrived_dest_datetime"), row.get("start_unloading_datetime"))
        row["lt_start_unload_to_end_unload"] = _fmt_duration(row.get("start_unloading_datetime"), row.get("end_unloading_datetime"))
        row["lt_full_leg"] = _fmt_duration(row.get("arrived_pickup_datetime"), row.get("end_unloading_datetime"))
        row["delivered_date"] = (row.get("end_unloading_datetime") or "")[:10]
    coords = get_port_coords_map()
    add_distances_to_requests(rows, coords)
    return rows

@app.post("/api/vendor-evaluations")
async def create_eval(request: Request):
    require_page_unlock(request, "evaluation")
    return {"ok": True}

@app.delete("/api/vendor-evaluations/{eid}")
def delete_eval(eid: int, request: Request):
    require_page_unlock(request, "evaluation")
    return {"ok": True}

# ---------------------------------------------------------------------------
# Cost Summary
# ---------------------------------------------------------------------------

def _foul_count(v):
    """Foul Trip Count Confirmation of a request (1 or 2; anything else counts as 1)."""
    try:
        n = int(v or 0)
    except (TypeError, ValueError):
        n = 0
    return n if n in (1, 2) else 1

def foul_fuel_costs(rate_match, base, status_id, foul_trip_count):
    """Foul Trip Cost of a request = its share of the trip price (Rate/Trip on drop 1, else
    the Additional drop rate - see price_request) x the card's Foul Trip % x the Foul Trip
    Count Confirmation (Foul Trip only). Returns (foul trip cost, 0): Fuel Surcharge and VAT
    are worked out per trip on Cost Analysis (cost_trips)."""
    base = base or 0
    foul_pct = float(rate_match.get("foul_trip_pct") or 0) if rate_match else 0
    try:
        cnt = int(foul_trip_count or 0)
    except (TypeError, ValueError):
        cnt = 0
    if cnt not in (1, 2):
        cnt = 1
    foul_cost = round(base * foul_pct / 100 * cnt, 2) if status_id == 7 and foul_pct else 0
    # Fuel Surcharge is no longer on the rate card: it is set (with VAT) for all vendors and
    # truck types under Rate Card Management > Fuel Surcharge & VAT and charged per trip.
    return foul_cost, 0

@app.get("/api/cost-summary")
def cost_summary(request: Request, date_from: Optional[str] = None, date_to: Optional[str] = None,
    account_id: Optional[str] = None, department_id: Optional[str] = None,
    origin_city: Optional[str] = None, destination_city: Optional[str] = None,
    vendor_id: Optional[str] = None, status_id: Optional[str] = None,
    truck_type_id: Optional[str] = None, mawb: Optional[str] = None, ids: Optional[str] = None,
    origin_port_id: Optional[str] = None, destination_port_id: Optional[str] = None):
    """Cost Analysis: one row per truck request with an equal share of its trip's cost, for trips
    whose Arrived pickup date is in the range (a trip that never arrived: its Foul Trip date).
    ids = several Trip IDs / Request #s (commas, spaces or new lines) - then the dates are optional.
    Dropdown filters take several values (cities '|')."""
    require_page_unlock(request, "cost")
    get_user(request)
    if not _id_tokens(ids) and not (date_from and date_to):
        raise HTTPException(400, "Fill in the Arrived Pickup date range, or search by Trip ID / Request #")
    return cost_trips(date_from, date_to, account_id, department_id, origin_city, destination_city,
                      vendor_id, status_id, truck_type_id, mawb, ids, origin_port_id, destination_port_id)

BULK_COST_FIELDS = ("toll_fee", "management_fee", "fuel", "parking", "miscellaneous", "manpower",
                    "toll", "welfare", "wh_rental", "toll_fee_easytrip", "toll_fee_autosweep")
# Bulk Cost Update (Toll Fee, Management Fee, Fuel, Parking, ...) was removed: Cost Analysis
# is by trip - Rate/Trip + Additional drops (Edit Cost per trip) + Fuel Surcharge + VAT.

# ---------------------------------------------------------------------------
# Google Sheets Sync Endpoints (public, no auth — for Apps Script)
# ---------------------------------------------------------------------------

# The sync endpoints return exactly what the matching app pages show, by calling the
# page's own API function as a read-only "Google Sheets Sync" master admin (no page
# password needed - the sheet is a scheduled export, not a person opening the page).
_SYNC_USER = contextvars.ContextVar("sync_user", default=None)
SYNC_IDENTITY = {"id": 0, "email": "google-sheets-sync", "name": "Google Sheets Sync", "role": "master_admin"}

def _sync_call(fn, **kw):
    from starlette.requests import Request as _Req
    req = _Req({"type": "http", "method": "GET", "scheme": "http", "server": ("sync", 80), "root_path": "",
                "path": "/api/sync", "headers": [], "query_string": b""})
    tok = _SYNC_USER.set(dict(SYNC_IDENTITY))
    try:
        return fn(req, **kw)
    finally:
        _SYNC_USER.reset(tok)

def _sync_attachments(rid):
    if LOCAL_MODE:
        atts = [a for a in _store["attachments"] if a.get("truck_request_id") == rid]
    else:
        atts = db_q("SELECT id, original_filename FROM truck_request_attachments WHERE truck_request_id=%s", (rid,))
    return [{"id": a.get("id"), "original_filename": a.get("original_filename", ""), "download_url": f"/api/attachments/{a.get('id')}/download"} for a in atts]

@app.get("/api/sync/masterlist")
def sync_masterlist():
    items = _sync_call(list_requests, per_page=1000000).get("items", [])
    drive = _drive_current_links()
    for r in items:
        if not isinstance(r.get("attachments"), list):
            r["attachments"] = _sync_attachments(r["id"])
        m = r.get("manifest") or None
        r["manifest_status"] = (f"Uploaded ({m.get('id_count', 0)} IDs)" if isinstance(m, dict) else "Missing")
        r["consolidated"] = "Yes" if r.get("is_consolidated") else ""
        r["initial_qty"] = r.get("initial_quantity") if r.get("initial_quantity") is not None else r.get("quantity")
        r["revised_qty_out"] = r.get("revised_qty") if r.get("revised_qty") is not None else r.get("quantity")
        r["foul_trip_approved"] = r.get("foul_trip_approved_by_email") or r.get("foul_trip_approved_by") or ""
        # Download links (relative; the sheet prefixes the app URL). A scan manifest only
        # exists once that scan has been ended - the same rule as the Masterlist links.
        r["manifest_url"] = f"/api/requests/{r['id']}/manifest/download" if isinstance(m, dict) else ""
        r["attachments"] = [dict(a, download_url=a.get("download_url") or f"/api/attachments/{a.get('id')}/download")
                            for a in (r.get("attachments") or []) if isinstance(a, dict) and (a.get("id") or a.get("download_url"))]
        base = trip_base(r.get("trip_id")) or f"req-{r['id']}"
        r["pickup_scan_status"] = "Pickup Scan Manifest" if r.get("pickup_scan_closed") else "Not ended yet"
        r["pickup_scan_url"] = f"/api/trips/{quote(str(base), safe='')}/pickup-scan/download" if r.get("pickup_scan_closed") else ""
        r["unload_scan_status"] = "Unloading Scan Manifest" if r.get("unload_scan_closed") else "Not ended yet"
        r["unload_scan_url"] = f"/api/requests/{r['id']}/unload-scan/download" if r.get("unload_scan_closed") else ""
        # Bag counts typed by the driver (no manifest, no scans): no file - the count instead.
        pmc, umc = r.get("pickup_manual_count"), r.get("unload_manual_count")
        if pmc is not None:
            r["pickup_scan_status"], r["pickup_scan_url"] = f"Bag count entered: {pmc}", ""
        if umc is not None:
            ref = pmc if pmc is not None else r.get("unload_count_ref")
            diff = (ref - umc) if ref is not None else None
            r["unload_scan_status"] = f"Bag count entered: {umc}" + (
                f" (discrepancy: {abs(diff)} {'short' if diff > 0 else 'extra'})" if diff else "")
            r["unload_scan_url"] = ""
        # Files already in the Google Drive backup link straight to Drive (only when Drive
        # holds the current version); anything not copied yet keeps the app's download link.
        if drive:
            rid = r["id"]
            for a in r["attachments"]:
                if drive.get(f"att:{a.get('id')}"):
                    a["download_url"] = drive[f"att:{a.get('id')}"]
            for key, field in ((f"mf:{rid}", "manifest_url"), (f"pick:{rid}", "pickup_scan_url"), (f"unl:{rid}", "unload_scan_url")):
                if r.get(field) and drive.get(key):
                    r[field] = drive[key]
    return items

@app.get("/api/sync/rates")
def sync_rates():
    """Rate Card Management sheet: every rate card (by city) - Valid start / end dates."""
    rows = _sync_call(list_rates)
    for r in rows:
        r["valid_start"] = str(r.get("effective_date") or "")[:10]
        r["valid_end"] = str(r.get("expiry_date") or "")[:10]
    return rows

@app.get("/api/sync/vat-rates")
def sync_vat_rates():
    rows = _sync_call(list_vat)
    for r in rows:
        r["vendors_text"] = ", ".join(r.get("vendor_names") or [])
    return rows

@app.get("/api/sync/fuel-surcharges")
def sync_fuel_surcharges():
    """Every vendor's Fuel Surcharge % (one row per vendor, Origin City -> Destination City and period)."""
    names = _vendor_name_map()
    out = []
    for e in sorted(_fuel_rows(), key=lambda e: (str(names.get(e["vendor_id"], "")).lower(), e["pair"], e["valid_start"])):
        out.append({"id": e.get("id"), "vendor_name": names.get(e["vendor_id"], ""), "origin_city": e.get("origin_city"),
                    "destination_city": e.get("destination_city"), "pct": e["pct"], "valid_start": e["valid_start"],
                    "valid_end": e["valid_end"], "updated_by": e.get("updated_by"),
                    "updated_at": to_gmt8(e.get("updated_at")) if e.get("updated_at") else None})
    return out

@app.get("/api/sync/evaluation")
def sync_evaluation():
    return _sync_call(list_evals)

@app.get("/api/sync/cost")
def sync_cost():
    """Cost Analysis sheet: one row per truck request, with its equal share of the trip's cost."""
    return _sync_call(cost_summary, date_from="1900-01-01", date_to="2999-12-31").get("rows", [])

@app.get("/api/sync/foul-trips")
def sync_foul_trips():
    items = _sync_call(foul_trip_review).get("items", [])
    for r in items:
        r["approval_status"] = "Approved" if r.get("foul_trip_approved_by") else "Awaiting Approval"
    return items

@app.get("/api/sync/trip-utilisation")
def sync_trip_utilisation():
    rows = _sync_call(trip_utilisation)
    for r in rows:
        r["initial_tier"] = (utilisation_tier(r.get("initial_utilisation")) or "").upper()
        r["revised_tier"] = (utilisation_tier(r.get("revised_utilisation")) or "").upper()
    return rows

@app.get("/api/sync/capacity-conversion")
def sync_capacity_conversion():
    cfg = load_capacity_conversion()
    pkgs = [row2d(x) for x in _store["packaging_types"]] if LOCAL_MODE else db_q("SELECT id, name, code FROM packaging_types WHERE is_active=1 ORDER BY name")
    base_id = cfg.get("base_packaging_type_id")
    base_name = next((p["name"] for p in pkgs if p["id"] == base_id), "")
    out = []
    for p in pkgs:
        f = 1.0 if p["id"] == base_id else conversion_factor(cfg, p["id"])
        out.append({"packaging_type": p.get("name", ""), "code": p.get("code", ""), "base_unit": base_name,
                    "is_base": "Yes" if p["id"] == base_id else "",
                    "factor": round(f, 6), "inverse": round(1 / f, 6) if f else ""})
    return out

@app.get("/api/sync/fleet")
def sync_fleet():
    if LOCAL_MODE:
        result = []
        for t in _store["trucks"]:
            tt = next((x for x in _store["truck_types"] if x["id"] == t.get("truck_type_id")), None)
            v = next((x for x in _store["vendors"] if x["id"] == t.get("vendor_id")), None)
            reqs = [r for r in _store["truck_requests"] if r.get("assigned_truck_id") == t["id"] and r.get("status_id") not in (4, 5, 7)]
            hist = [h for h in _store["truck_request_history"] if h.get("truck_id") == t["id"] and h.get("status_id") in (4, 5, 7)]
            caps = next((c for c in _store["truck_type_capacities"] if c.get("truck_type_id") == t.get("truck_type_id")), None)
            result.append({**t, "truck_type_name": tt["name"] if tt else "", "vendor_name": v["name"] if v else "",
                "active_requests": [{"id": r["id"], "request_number": r.get("request_number",""),
                    "origin_port_name": next((p["name"] for p in _store["ports"] if p["id"] == r.get("origin_port_id")), ""),
                    "destination_port_name": next((p["name"] for p in _store["ports"] if p["id"] == r.get("destination_port_id")), ""),
                    "status_name": next((s["name"] for s in _store["truck_statuses"] if s["id"] == r.get("status_id")), "")}
                    for r in reqs],
                "history_count": len({h["truck_request_id"] for h in hist}), "capacity": caps.get("max_quantity") if caps else None})
        return result
    return db_q("""SELECT t.*, tt.name as truck_type_name, v.name as vendor_name,
        (SELECT COUNT(*) FROM truck_requests WHERE assigned_truck_id=t.id AND status_id NOT IN (4,5,7)) as active_requests,
        (SELECT COUNT(DISTINCT truck_request_id) FROM truck_request_history WHERE truck_id=t.id AND status_id IN (4,5,7)) as history_count,
        (SELECT max_quantity FROM truck_type_capacities WHERE truck_type_id=t.truck_type_id LIMIT 1) as capacity
        FROM trucks t LEFT JOIN truck_types tt ON t.truck_type_id=tt.id
        LEFT JOIN vendors v ON t.vendor_id=v.id ORDER BY t.plate_number""")

@app.get("/api/sync/ports")
def sync_ports():
    if LOCAL_MODE: return [row2d(x) for x in _store["ports"]]
    return db_q("SELECT * FROM ports WHERE is_active=1 ORDER BY name")

@app.get("/api/sync/accounts")
def sync_accounts():
    if LOCAL_MODE: return [row2d(x) for x in _store["accounts"]]
    return db_q("SELECT * FROM accounts ORDER BY is_active DESC, name")

@app.get("/api/sync/departments")
def sync_departments():
    if LOCAL_MODE: return [row2d(x) for x in _store["departments"]]
    return db_q("SELECT * FROM departments WHERE is_active=1 ORDER BY name")

@app.get("/api/sync/packaging")
def sync_packaging():
    if LOCAL_MODE: return [row2d(x) for x in _store["packaging_types"]]
    return db_q("SELECT * FROM packaging_types WHERE is_active=1 ORDER BY name")

@app.get("/api/sync/statuses")
def sync_statuses():
    if LOCAL_MODE: return [row2d(x) for x in _store["truck_statuses"]]
    return db_q("SELECT * FROM truck_statuses WHERE is_active=1 ORDER BY id")

@app.get("/api/sync/truck-types")
def sync_truck_types():
    if LOCAL_MODE:
        result = []
        for t in _store["truck_types"]:
            caps = [c for c in _store["truck_type_capacities"] if c["truck_type_id"] == t["id"]]
            for c in caps:
                c["packaging_type_name"] = next((p["name"] for p in _store["packaging_types"] if p["id"] == c["packaging_type_id"]), "")
            result.append({**t, "capacities": caps})
        return result
    rows = db_q("SELECT * FROM truck_types WHERE is_active=1 ORDER BY name")
    for r in rows:
        r["capacities"] = db_q("""SELECT c.*, pt.name as packaging_type_name
            FROM truck_type_capacities c LEFT JOIN packaging_types pt ON c.packaging_type_id=pt.id
            WHERE c.truck_type_id=%s""", (r["id"],))
    return rows

@app.get("/api/sync/vendors")
def sync_vendors():
    if LOCAL_MODE: return [row2d(x) for x in _store["vendors"]]
    return db_q("SELECT * FROM vendors WHERE is_active=1 ORDER BY name")

# ---------------------------------------------------------------------------
# Frontend
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# Settings kept in the app (app_settings): small values the master admin changes.
# ---------------------------------------------------------------------------

def _setting_get(key):
    if LOCAL_MODE:
        return (_store.get("app_settings") or {}).get(key)
    try:
        row = db_1("SELECT setting_value FROM app_settings WHERE setting_key=%s", (key,))
    except Exception:
        return None
    return row.get("setting_value") if row else None

def _setting_set(key, value, email=""):
    if LOCAL_MODE:
        s = _store.setdefault("app_settings", {})
        if value is None:
            s.pop(key, None)
        else:
            s[key] = value
        return
    if value is None:
        db_x("DELETE FROM app_settings WHERE setting_key=%s", (key,))
        return
    db_x("""INSERT INTO app_settings (setting_key, setting_value, updated_by, updated_at)
        VALUES (%s,%s,%s,%s) ON DUPLICATE KEY UPDATE setting_value=VALUES(setting_value),
        updated_by=VALUES(updated_by), updated_at=VALUES(updated_at)""", (key, value, email, nows()))


# ---------------------------------------------------------------------------
# Google Chat alerts. One incoming webhook (set by the master admin on the Google Chat
# Alerts page, or the GOOGLE_CHAT_WEBHOOK_URL environment variable) receives a message
# when a trip gets its driver, departs, a drop is delivered, or a vendor marks a request
# Foul Trip / Cancelled. Alerts are built and sent in the background: a slow or failing
# Google Chat never delays or breaks the action that triggered it. Every alert is logged.
# ---------------------------------------------------------------------------
import threading as _threading
import urllib.request as _urlreq
import urllib.error as _urlerr

CHAT_ALERT_TYPES = [
    ("driver_assigned", "Trip assigned to driver / fleet",
     "Vendor Truck Assignment: a driver / fleet account is assigned to a trip (\U0001F504 when the trip is moved to another driver)."),
    ("departed", "Trip departed (Allocated → In Transit)",
     "Scanning App: the driver taps Depart."),
    ("delivered", "Drop delivered (In Transit → Delivered)",
     "Scanning App: the driver taps Finish Drop."),
    ("foul_trip", "Foul Trip",
     "A vendor or internal user changes a truck request to Foul Trip (the header names the vendor, or the internal user)."),
    ("cancelled", "Cancelled",
     "A vendor or internal user changes a truck request to Cancelled, including Reject on Pending Allocation (the header names the vendor, or the internal user)."),
    ("override_request", "Override approval request",
     "Scanning App: the driver ends the pickup scan with bags not on the manifest. The roles ticked for in-website alerts can approve or reject them (Master Admin always can); the driver can only end the pickup scan after that."),
]
CHAT_ALERT_LABEL = {k: lbl for k, lbl, _ in CHAT_ALERT_TYPES}
CHAT_ALERT_LABEL["test"] = "Test alert"
CHAT_WEBHOOK_ENV = "GOOGLE_CHAT_WEBHOOK_URL"
# One emoji per alert, at the start of its header, so each kind is easy to tell apart in Chat.
CHAT_ALERT_EMOJI = {"driver_assigned": "\U0001F4CB", "reassigned": "\U0001F504", "departed": "\U0001F69A",
                    "delivered": "\u2705", "foul_trip": "\u26A0\uFE0F", "cancelled": "\u274C", "test": "\U0001F514",
                    "override_request": "\u270B"}
CHAT_TEXT_MAX = 3900          # Google Chat caps a text message at 4,096 characters
_CHAT_URL_RE = re.compile(r"^https://chat\.googleapis\.com/v1/spaces/[A-Za-z0-9_-]+/messages\?[^\s<>\"']+$")

def _chat_url_ok(url):
    url = str(url or "").strip()
    if _CHAT_URL_RE.match(url):
        return True
    # Local runs (no database) may point at a test receiver on this machine.
    return LOCAL_MODE and bool(re.match(r"^http://(127\.0\.0\.1|localhost)(:\d+)?/", url))

def _chat_config():
    url = (_setting_get("chat_webhook_url") or "").strip()
    source = "app" if url else ""
    if not url:
        url = os.environ.get(CHAT_WEBHOOK_ENV, "").strip()
        source = "env" if url else ""
    try:
        en = json.loads(_setting_get("chat_alerts_enabled") or "{}")
    except Exception:
        en = {}
    if not isinstance(en, dict):
        en = {}
    return {"url": url, "source": source,
            "enabled": {k: bool(en.get(k, True)) for k, _, _ in CHAT_ALERT_TYPES}}

def _chat_mask(url):
    """Show where the webhook points without revealing its key / token."""
    if not url:
        return ""
    m = re.match(r"^(https://chat\.googleapis\.com/v1/spaces/)([A-Za-z0-9_-]+)", url)
    if m:
        sp = m.group(2)
        return f"{m.group(1)}{sp[:4]}…/messages?key=••••&token=••••"
    return url.split("?")[0] + ("?••••" if "?" in url else "")

def _chat_log(atype, trip, reqno, status, detail):
    rec = {"alert_type": atype, "trip_id": str(trip or "")[:64], "request_number": str(reqno or "")[:64],
           "status": status, "detail": str(detail or "")[:500], "created_at": nows()}
    try:
        if LOCAL_MODE:
            lst = _store.setdefault("chat_alert_log", [])
            rec["id"] = (lst[-1]["id"] + 1) if lst else 1
            lst.append(rec)
            del lst[:-500]
            return
        db_i("""INSERT INTO chat_alert_log (alert_type, trip_id, request_number, status, detail, created_at)
            VALUES (%s,%s,%s,%s,%s,%s)""", (rec["alert_type"], rec["trip_id"], rec["request_number"],
                                          rec["status"], rec["detail"], rec["created_at"]))
        if secrets.randbelow(50) == 0:
            cutoff = (datetime.now(_GMT8) - timedelta(days=180)).strftime("%Y-%m-%d %H:%M:%S")
            db_x("DELETE FROM chat_alert_log WHERE created_at < %s", (cutoff,))
    except Exception:
        pass

def _chat_post(url, text, timeout=10):
    data = json.dumps({"text": text}).encode("utf-8")
    req = _urlreq.Request(url, data=data, method="POST",
                          headers={"Content-Type": "application/json; charset=UTF-8"})
    with _urlreq.urlopen(req, timeout=timeout) as r:
        return r.status

# Alerts of the same trip are grouped in one Google Chat thread: the webhook is called with a
# threadKey (the trip's base ID, e.g. 11E-00087 - the drops 11E-00087-A/-B share it). The first
# alert starts the thread; later ones reply in it. Alerts with no trip yet use their request #.
CHAT_THREAD_OPTION = "REPLY_MESSAGE_FALLBACK_TO_NEW_THREAD"

def _chat_thread_key(trip, reqno=None):
    t = str(trip or "").strip()
    base = trip_base(t) if re.search(r"[A-Za-z0-9]", t) else None   # "-" = no trip yet
    if base and not base.startswith("req-"):
        key = "trip-" + base
    elif reqno and str(reqno).strip():
        key = "request-" + str(reqno).strip()
    else:
        return None
    return re.sub(r"[^A-Za-z0-9_.\-]", "_", key)[:120]

def _chat_thread_url(url, trip, reqno=None):
    """The webhook URL with this alert's thread (any threadKey / messageReplyOption already
    in the pasted URL is replaced). Unchanged when the alert has no trip or request."""
    key = _chat_thread_key(trip, reqno)
    if not key:
        return url
    from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode
    p = urlsplit(url)
    q = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True) if k not in ("threadKey", "messageReplyOption")]
    q += [("threadKey", key), ("messageReplyOption", CHAT_THREAD_OPTION)]
    return urlunsplit((p.scheme, p.netloc, p.path, urlencode(q), p.fragment))

def _chat_split(text):
    """Messages of at most CHAT_TEXT_MAX characters, split between blocks (blank lines)."""
    if len(text) <= CHAT_TEXT_MAX:
        return [text]
    blocks, out, cur = text.split("\n\n"), [], ""
    for b in blocks:
        b = b[:CHAT_TEXT_MAX]
        if cur and len(cur) + 2 + len(b) > CHAT_TEXT_MAX:
            out.append(cur)
            cur = "_(continued)_\n" + b
        else:
            cur = (cur + "\n\n" + b) if cur else b
    if cur:
        out.append(cur)
    return out

def _chat_deliver(atype, text, trip, reqno, url):
    """Send one alert (in parts if it is long); returns (status, detail) and logs it."""
    status, detail = "sent", ""
    parts = _chat_split(text)
    post_url = _chat_thread_url(url, trip, reqno)   # same trip -> same Google Chat thread
    for i, part in enumerate(parts):
        ok, last = False, ""
        for attempt in range(2):
            try:
                code = _chat_post(post_url, part)
                ok, last = True, f"HTTP {code}"
                break
            except _urlerr.HTTPError as e:
                try:
                    body = e.read()[:200].decode("utf-8", "replace")
                except Exception:
                    body = ""
                last = f"Google Chat answered HTTP {e.code}" + (f": {body}" if body else "")
                if e.code not in (429, 500, 502, 503, 504):
                    break
            except Exception as e:
                last = f"Could not reach Google Chat ({type(e).__name__}: {e})"
            time.sleep(2)
        if not ok:
            status, detail = "failed", last
            break
        detail = last + (f" ({len(parts)} messages)" if len(parts) > 1 else "")
    _chat_log(atype, trip, reqno, status, detail)
    return status, detail

def _chat_run(atype, build, meta=None):
    try:
        cfg = _chat_config()
        chat_on = cfg["enabled"].get(atype, True)
        web_roles = _web_roles_for(atype)
        if not chat_on and not web_roles:
            return
        built = build()
        if not built:
            return
        text, trip, reqno = built
        if web_roles:
            _web_store(atype, text, trip, reqno, web_roles, meta)
        if not chat_on:
            return
        if not cfg["url"]:
            _chat_log(atype, trip, reqno, "skipped", "No Google Chat webhook is set")
            return
        if not _chat_url_ok(cfg["url"]):
            _chat_log(atype, trip, reqno, "failed", "The webhook is not a Google Chat webhook URL")
            return
        _chat_deliver(atype, text, trip, reqno, cfg["url"])
    except Exception as e:
        _chat_log(atype, "", "", "failed", f"Alert could not be prepared ({type(e).__name__}: {e})")

def chat_alert(atype, build, meta=None):
    """Queue one alert (Google Chat and / or in-website). `build()` returns
    (text, trip_id, request_number) or None; `meta` says which trip / request it is about."""
    try:
        _threading.Thread(target=_chat_run, args=(atype, build, meta), daemon=True).start()
    except Exception:
        pass

# --- In-website alerts ---------------------------------------------------------
# The same alerts can also pop up inside the website for users who have it open.
# Who gets each alert is set per alert and per role on the Google Chat Alerts page
# (a grid). Vendor users only get alerts about their own vendor's trips. Each alert is
# saved once (web_alerts) with the roles it was meant for; open pages poll
# /api/alerts/feed. What each user has read is kept as "read up to alert id".
WEB_ALERT_ROLES = ("viewer", "normal_user", "admin", "master_admin", "vendor")
WEB_ALERT_DEFAULT = ("admin", "master_admin")
WEB_ALERT_KEEP_DAYS = 7         # alerts are kept for 7 days, then deleted
WEB_ALERT_WINDOW_DAYS = 7       # the bell shows alerts from the last 7 days
WEB_ALERT_LIST = 30             # latest alerts listed under the bell
WEB_ALERT_TEXT_MAX = 20000

def _web_config():
    try:
        raw = json.loads(_setting_get("web_alerts") or "{}")
    except Exception:
        raw = {}
    if not isinstance(raw, dict):
        raw = {}
    roles = raw.get("roles") if isinstance(raw.get("roles"), dict) else {}
    out = {}
    for k, _, _ in CHAT_ALERT_TYPES:
        v = roles.get(k, list(WEB_ALERT_DEFAULT))
        out[k] = [r for r in WEB_ALERT_ROLES if isinstance(v, list) and r in v]
    return {"enabled": bool(raw.get("enabled", True)), "roles": out}

def _web_roles_for(atype):
    try:
        cfg = _web_config()
    except Exception:
        return []
    if atype == OV_ALERT:
        # An approval request is part of the work, not just a notice: the driver cannot end
        # the pickup scan until someone decides. So it ignores the "Send in-website alerts"
        # switch, never goes to vendors, and always reaches Master Admin (who can decide).
        return _ov_alert_roles(cfg)
    return cfg["roles"].get(atype, []) if cfg["enabled"] else []

def _ov_alert_roles(cfg=None):
    cfg = cfg or _web_config()
    roles = [r for r in (cfg["roles"].get(OV_ALERT) or []) if r != "vendor"]
    return roles + (["master_admin"] if "master_admin" not in roles else [])

def _ov_sees(user):
    """Whether this user gets override approval requests under the bell - worked out from
    the settings now (not when the request was sent), so ticking a role later also shows
    it the requests that are still waiting."""
    role = str((user or {}).get("role") or "")
    if not role or is_vendor_role(role) or role in ("vendor", DRIVER_FLEET_ROLE, "new_user"):
        return False
    try:
        return role in _ov_alert_roles()
    except Exception:
        return role == "master_admin"

def _web_role_key(role):
    """The grid column a user's role falls under ("vendor" for every vendor role)."""
    role = str(role or "")
    if is_vendor_role(role) or role == "vendor":
        return "vendor"
    return role if role in WEB_ALERT_ROLES else None

def _web_split(text):
    lines = str(text or "").split("\n")
    title = (lines[0] if lines else "").replace("*", "").strip()[:255]
    body = "\n".join(lines[1:]).strip()[:WEB_ALERT_TEXT_MAX]
    return title, body

def _web_meta(meta):
    """(request_id, vendor_id) the alert is about."""
    meta = meta or {}
    rid, vid = meta.get("rid"), meta.get("vendor_id")
    try:
        if rid:
            rows = _alert_rows([rid])
            if rows:
                vid = rows[0].get("vendor_id") or vid
        elif meta.get("base"):
            rows = _ordered(_rows_for_base(meta["base"]))
            if rows:
                rid = rows[0].get("id")
                vid = next((r.get("vendor_id") for r in rows if r.get("vendor_id")), None) or vid
    except Exception:
        pass
    return rid, vid

def _web_store(atype, text, trip, reqno, roles, meta=None, target_email=None):
    try:
        title, body = _web_split(text)
        rid, vid = _web_meta(meta) if not target_email else (None, None)
        rec = {"alert_type": atype, "trip_id": str(trip or "")[:64], "request_number": str(reqno or "")[:64],
               "request_id": rid, "vendor_id": vid, "roles": ",".join(roles or []),
               "target_email": target_email, "title": title, "body": body, "created_at": nows(),
               "ref_id": (meta or {}).get("ref_id")}
        if LOCAL_MODE:
            lst = _store.setdefault("web_alerts", [])
            rec["id"] = (lst[-1]["id"] + 1) if lst else 1
            lst.append(rec)
            del lst[:-1000]
            return rec["id"]
        new_id = db_i("""INSERT INTO web_alerts (alert_type, trip_id, request_number, request_id, vendor_id,
            roles, target_email, title, body, created_at, ref_id) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            (rec["alert_type"], rec["trip_id"], rec["request_number"], rid, vid, rec["roles"],
             target_email, title, body, rec["created_at"], rec["ref_id"]))
        _web_cleanup()
        return new_id
    except Exception:
        return None

_web_clean_at = [0.0]

def _web_cleanup(force=False):
    """Delete alerts older than WEB_ALERT_KEEP_DAYS (at most once an hour per server)."""
    if not force and time.time() - _web_clean_at[0] < 3600:
        return
    _web_clean_at[0] = time.time()
    cutoff = (datetime.now(_GMT8) - timedelta(days=WEB_ALERT_KEEP_DAYS)).strftime("%Y-%m-%d %H:%M:%S")
    try:
        if LOCAL_MODE:
            _store["web_alerts"] = [r for r in _store.get("web_alerts", []) if str(r.get("created_at")) >= cutoff]
        else:
            db_x("DELETE FROM web_alerts WHERE created_at < %s", (cutoff,))
    except Exception:
        pass

def _web_visible(row, user, vid_cache):
    email = (user or {}).get("email") or ""
    if row.get("target_email"):
        return row["target_email"] == email
    if row.get("alert_type") == OV_ALERT:
        if "ov" not in vid_cache:
            vid_cache["ov"] = _ov_sees(user)
        return vid_cache["ov"]
    key = _web_role_key(user.get("role"))
    if not key or key not in str(row.get("roles") or "").split(","):
        return False
    if key == "vendor":
        if "v" not in vid_cache:
            vid_cache["v"] = vendor_id_for_role(user.get("role"))
        return vid_cache["v"] is not None and row.get("vendor_id") == vid_cache["v"]
    return True

def _web_recent(after_id=0):
    since = (datetime.now(_GMT8) - timedelta(days=WEB_ALERT_WINDOW_DAYS)).strftime("%Y-%m-%d %H:%M:%S")
    if LOCAL_MODE:
        return [dict(r) for r in reversed(_store.get("web_alerts", []))
                if str(r.get("created_at")) >= since and r["id"] > after_id][:500]
    return db_q("""SELECT * FROM web_alerts WHERE created_at >= %s AND id > %s
        ORDER BY id DESC LIMIT 500""", (since, int(after_id)))

WEB_OV_LIST = 200   # override approval requests listed under the bell (all of the last 7 days)

def _web_recent_ov():
    """Override approval requests of the window, fetched on their own so busy days of other
    alerts can never push a waiting request out of the list."""
    since = (datetime.now(_GMT8) - timedelta(days=WEB_ALERT_WINDOW_DAYS)).strftime("%Y-%m-%d %H:%M:%S")
    if LOCAL_MODE:
        return [dict(r) for r in reversed(_store.get("web_alerts", []))
                if r.get("alert_type") == OV_ALERT and str(r.get("created_at")) >= since][:WEB_OV_LIST]
    return db_q("""SELECT * FROM web_alerts WHERE alert_type=%s AND created_at >= %s
        ORDER BY id DESC LIMIT %s""", (OV_ALERT, since, WEB_OV_LIST))

def _web_last_read(email):
    if LOCAL_MODE:
        return int((_store.get("web_alert_reads") or {}).get(email, 0))
    row = db_1("SELECT last_read_id FROM web_alert_reads WHERE user_email=%s", (email,))
    return int(row["last_read_id"]) if row else 0

# Override approval requests have their own tab under the bell, so they keep their own
# "read up to" marker (stored beside the user's normal one under this suffix).
WEB_OV_READ_SUFFIX = "#override"

def _web_last_read_ov(email, general):
    key = email + WEB_OV_READ_SUFFIX
    if LOCAL_MODE:
        reads = _store.get("web_alert_reads") or {}
        return int(reads[key]) if key in reads else general
    row = db_1("SELECT last_read_id FROM web_alert_reads WHERE user_email=%s", (key,))
    return int(row["last_read_id"]) if row else general

def _web_set_read(email, up_to):
    if LOCAL_MODE:
        reads = _store.setdefault("web_alert_reads", {})
        reads[email] = max(int(reads.get(email, 0)), int(up_to))
        return
    db_x("""INSERT INTO web_alert_reads (user_email, last_read_id, updated_at) VALUES (%s,%s,%s)
        ON DUPLICATE KEY UPDATE last_read_id=GREATEST(last_read_id, VALUES(last_read_id)),
        updated_at=VALUES(updated_at)""", (email, int(up_to), nows()))

def _web_user(request):
    u = get_user(request)
    if u.get("role") in ("new_user", DRIVER_FLEET_ROLE):
        raise HTTPException(403, "Your role does not get in-website alerts")
    return u

@app.get("/api/alerts/feed", tags=["alerts"])
def web_alert_feed(request: Request, after: int = 0):
    """In-website alerts for the signed-in user (by role; vendor roles only their own
    vendor's trips): the latest list, the unread count, and any alert newer than `after`."""
    u = _web_user(request)
    _web_cleanup()
    cfg = _web_config()
    key = _web_role_key(u.get("role"))
    sees_ov = _ov_sees(u)
    gets_any = (cfg["enabled"] and bool(key) and any(key in v for v in cfg["roles"].values())) or sees_ov
    cache = {}
    plain = [r for r in _web_recent() if r.get("alert_type") != OV_ALERT and _web_visible(r, u, cache)]
    ov_rows = [r for r in _web_recent_ov() if _web_visible(r, u, cache)]
    rows = sorted(plain + ov_rows, key=lambda r: r["id"], reverse=True)
    last_read = _web_last_read(u.get("email") or "")
    last_read_ov = _web_last_read_ov(u.get("email") or "", last_read)
    def _unread(r):
        return r["id"] > (last_read_ov if r.get("alert_type") == OV_ALERT else last_read)
    out_rows = []
    # The latest alerts, plus every approval request of the window (their own tab).
    listed = sorted(plain[:WEB_ALERT_LIST] + ov_rows, key=lambda r: r["id"], reverse=True)
    for r in listed:
        out_rows.append({"id": r["id"], "alert_type": r.get("alert_type"),
                         "alert_label": CHAT_ALERT_LABEL.get(r.get("alert_type"), r.get("alert_type")),
                         "emoji": CHAT_ALERT_EMOJI.get(r.get("alert_type"), ""),
                         "title": r.get("title") or "", "body": r.get("body") or "",
                         "trip_id": r.get("trip_id") or "", "request_number": r.get("request_number") or "",
                         "request_id": r.get("request_id"), "created_at": to_gmt8(r.get("created_at")),
                         "tab": "override" if r.get("alert_type") == OV_ALERT else "alerts",
                         "unread": _unread(r)})
        if r.get("alert_type") == OV_ALERT and r.get("ref_id"):
            # An approval request: where it stands now, and whether this user may decide.
            rv = _ov_review(int(r["ref_id"]))
            if rv:
                pub = _ov_pub(rv)
                pub["can_decide"] = _ov_can_decide(u) and rv.get("status") == "pending"
                out_rows[-1]["review"] = pub
    waiting = sum(1 for x in out_rows if (x.get("review") or {}).get("can_decide"))
    return {"enabled": bool(gets_any or rows), "items": out_rows,
            "unread": sum(1 for r in rows if _unread(r)),
            "unread_alerts": sum(1 for r in rows if r.get("alert_type") != OV_ALERT and _unread(r)),
            "unread_override": sum(1 for r in ov_rows if _unread(r)),
            "override_waiting": waiting,
            "latest_id": rows[0]["id"] if rows else 0,
            "new": [x for x in out_rows if x["id"] > int(after or 0)],
            "last_read_id": last_read, "last_read_override_id": last_read_ov}

@app.post("/api/alerts/read", tags=["alerts"])
async def web_alert_read(request: Request):
    """Mark the user's in-website alerts as read up to an alert id (all of them when omitted).
    `tab`: "alerts" (normal alerts only), "override" (override approval requests only) or
    omitted (both)."""
    u = _web_user(request)
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    tab = body.get("tab")
    if tab not in (None, "alerts", "override"):
        raise HTTPException(400, "tab must be alerts or override")
    up_to = body.get("up_to")
    if up_to is None:
        rows = _web_recent()
        up_to = rows[0]["id"] if rows else 0
    try:
        up_to = int(up_to)
    except (TypeError, ValueError):
        raise HTTPException(400, "up_to must be an alert id")
    email = u.get("email") or ""
    general = _web_last_read(email)
    ov_key = email + WEB_OV_READ_SUFFIX
    # First time: the override marker starts where the normal one was.
    _web_set_read(ov_key, _web_last_read_ov(email, general))
    if tab in (None, "alerts"):
        _web_set_read(email, max(0, up_to))
    if tab in (None, "override"):
        _web_set_read(ov_key, max(0, up_to))
    return {"ok": True, "last_read_id": _web_last_read(email),
            "last_read_override_id": _web_last_read_ov(email, general)}

@app.post("/api/admin/web-alerts/test", tags=["admin"])
def test_web_alert(request: Request):
    """Send a test in-website alert to yourself (roles with the Google Chat Alerts page)."""
    u = require_page(request, "chat-alerts")
    text = (f"{CHAT_ALERT_EMOJI['test']} *Test alert — in-website*\n"
            f"In-website alerts are working on this browser.\n*Sent by:* {u.get('name') or u.get('email')}")
    new_id = _web_store("test", text, "", "", [], target_email=u.get("email") or "")
    if not new_id:
        raise HTTPException(500, "The test alert could not be saved")
    return {"ok": True, "id": new_id}

# --- What goes into the alerts ----------------------------------------------

def _fmt_dt(v):
    if not v:
        return "-"
    s = str(to_gmt8(v) or v).replace("T", " ")
    for fmt, n in (("%Y-%m-%d %H:%M:%S", 19), ("%Y-%m-%d %H:%M", 16)):
        try:
            return datetime.strptime(s[:n], fmt).strftime("%b %d, %Y, %I:%M %p")
        except ValueError:
            pass
    try:
        return datetime.strptime(s[:10], "%Y-%m-%d").strftime("%b %d, %Y")
    except ValueError:
        return s

def _fmt_d(v):
    if not v:
        return "-"
    s = str(to_gmt8(v) or v)
    try:
        return datetime.strptime(s[:10], "%Y-%m-%d").strftime("%b %d, %Y")
    except ValueError:
        return s

def _v(x):
    s = str(x if x is not None else "").strip()
    return s or "-"

def _alert_rows(ids):
    """Truck requests with the names an alert shows (account, packaging, ports, Revised Qty)."""
    ids = [i for i in ids if i]
    if not ids:
        return []
    if LOCAL_MODE:
        out = []
        for x in _store["truck_requests"]:
            if x["id"] in ids:
                r = row2d(dict(x))
                r["account_name"] = next((a["name"] for a in _store["accounts"] if a["id"] == r.get("account_id")), "")
                r["packaging_type_name"] = next((p["name"] for p in _store["packaging_types"] if p["id"] == r.get("packaging_type_id")), "")
                r["origin_port_name"] = next((p["name"] for p in _store["ports"] if p["id"] == r.get("origin_port_id")), "")
                r["destination_port_name"] = next((p["name"] for p in _store["ports"] if p["id"] == r.get("destination_port_id")), "")
                out.append(r)
    else:
        out = db_q("""SELECT tr.*, a.name as account_name, pt.name as packaging_type_name,
            po.name as origin_port_name, pd.name as destination_port_name
            FROM truck_requests tr LEFT JOIN accounts a ON tr.account_id=a.id
            LEFT JOIN packaging_types pt ON tr.packaging_type_id=pt.id
            LEFT JOIN ports po ON tr.origin_port_id=po.id
            LEFT JOIN ports pd ON tr.destination_port_id=pd.id
            WHERE tr.id IN %s""", ([int(i) for i in ids],))
    for r in out:
        rr = _rev_row(r["id"])
        r["revised_qty_alert"] = _revised_qty(rr) if rr is not None else (r.get("quantity") or 0)
    return out

def _alert_truck(tid):
    if not tid:
        return {"plate": "", "type": "", "vendor": ""}
    if LOCAL_MODE:
        t = next((x for x in _store["trucks"] if x["id"] == tid), None) or {}
        return {"plate": t.get("plate_number") or "",
                "type": next((tt["name"] for tt in _store["truck_types"] if tt["id"] == t.get("truck_type_id")), ""),
                "vendor": next((v["name"] for v in _store["vendors"] if v["id"] == t.get("vendor_id")), "")}
    t = db_1("""SELECT t.plate_number, tt.name as type_name, v.name as vendor_name FROM trucks t
        LEFT JOIN truck_types tt ON t.truck_type_id=tt.id LEFT JOIN vendors v ON t.vendor_id=v.id
        WHERE t.id=%s""", (tid,)) or {}
    return {"plate": t.get("plate_number") or "", "type": t.get("type_name") or "", "vendor": t.get("vendor_name") or ""}

def _alert_driver(did):
    if not did:
        return {}
    d = _driver_row(did) or {}
    if LOCAL_MODE and d and not d.get("vendor_name"):
        d["vendor_name"] = next((v["name"] for v in _store["vendors"] if v["id"] == d.get("vendor_id")), "")
    return d

def _trip_label(base, rows):
    if base and not str(base).startswith("req-"):
        return base
    return next((r.get("trip_id") for r in rows if r.get("trip_id")), "") or "-"

def _alert_trip_text(atype, base, extra_head=None):
    """Trip alert (driver assigned / departed): trip, driver, truck, then each request."""
    all_rows = [r for r in _rows_for_base(base) if r.get("status_id") not in (5, 7)]
    if not all_rows:
        return None
    rows = _alert_rows([r.get("id") for r in all_rows])
    by_id = {r["id"]: r for r in rows}
    ordered = [by_id[r["id"]] for r in _ordered(all_rows) if r.get("id") in by_id]
    lead = ordered[0]
    did = next((r.get("driver_account_id") for r in ordered if r.get("driver_account_id")), None)
    d = _alert_driver(did)
    tk = _alert_truck(next((r.get("assigned_truck_id") for r in ordered if r.get("assigned_truck_id")), None) or d.get("truck_id"))
    fcs = sorted(str(to_gmt8(r.get("final_call_datetime"))) for r in ordered if r.get("final_call_datetime"))
    fc = fcs[0] if fcs else None
    origins = []
    for r in ordered:
        o = r.get("origin_port_name") or ""
        if o and o not in origins:
            origins.append(o)
    trip = _trip_label(base, ordered)
    title = {"driver_assigned": "Trip assigned to driver / fleet",
             "departed": "Trip departed — now In Transit"}.get(atype, "Trip update")
    if atype == "driver_assigned" and extra_head == "reassigned":
        title = "Trip re-assigned to another driver / fleet"
    emo = CHAT_ALERT_EMOJI["reassigned" if (atype == "driver_assigned" and extra_head == "reassigned") else atype]
    lines = [f"{emo} *{title}*"]
    if atype == "departed":
        ap = sorted(str(to_gmt8(r.get("arrived_pickup_datetime"))) for r in ordered if r.get("arrived_pickup_datetime"))
        el = sorted(str(to_gmt8(r.get("end_loading_datetime"))) for r in ordered if r.get("end_loading_datetime"))
        lines.append(f"*Arrived Pickup:* {_fmt_dt(ap[0] if ap else None)}")
        lines.append(f"*End Loading:* {_fmt_dt(el[-1] if el else None)}")
    lines += [f"*Trip ID:* {trip}",
              f"*Driver / Fleet username:* {_v(d.get('username'))}",
              f"*Driver name:* {_v(d.get('driver_name'))}",
              f"*Phone number:* {_v(d.get('driver_phone'))}",
              f"*Vendor:* {_v(d.get('vendor_name') or tk['vendor'])}",
              f"*Truck plate #:* {_v(tk['plate'] or d.get('plate_number'))}",
              f"*Truck type:* {_v(tk['type'] or d.get('truck_type_name'))}",
              f"*Origin port:* {_v(', '.join(origins))}",
              f"*Final Call:* {_fmt_dt(fc) if fc else 'Not set (Initial Call TBC applies)'}"]
    if atype == "departed":
        late = next((str(r.get("late_reason")).strip() for r in ordered if str(r.get("late_reason") or "").strip()), "")
        if late:
            lines.append(f"*Late reason:* {late}")
    blocks = ["\n".join(lines), f"*Truck requests on this trip ({len(ordered)})*"]
    for r in ordered:
        b = [f"*Drop {_drop_no(r, all_rows)} — {_v(r.get('request_number'))}*",
             f"International MAWB: {_v(r.get('international_mawb'))}",
             f"Domestic MAWB: {_v(r.get('domestic_mawb'))}",
             f"Account: {_v(r.get('account_name'))}",
             f"Packaging: {_v(r.get('packaging_type_name'))}",
             f"Revised Qty: {_v(r.get('revised_qty_alert'))}",
             f"Destination port: {_v(r.get('destination_port_name'))}"]
        if not fc:
            b.append(f"Initial Call (TBC): {_fmt_dt(r.get('call_datetime'))}")
        blocks.append("\n".join(b))
    return "\n\n".join(blocks), trip, lead.get("request_number") if len(ordered) == 1 else ""

def _alert_vendor_name(r, d=None, tk=None):
    """Vendor of a request: its own vendor, else its truck's, else its driver's."""
    vid = r.get("vendor_id")
    if vid:
        if LOCAL_MODE:
            n = next((v["name"] for v in _store["vendors"] if v["id"] == vid), "")
        else:
            n = (db_1("SELECT name FROM vendors WHERE id=%s", (vid,)) or {}).get("name") or ""
        if n:
            return n
    return (tk or {}).get("vendor") or (d or {}).get("vendor_name") or ""

def _alert_request_text(atype, rid, before=None, by_user=None):
    """Request alert (delivered / foul trip / cancelled). `before` holds the request's
    driver / truck / vendor from just before the change, in case the change cleared them."""
    rows = _alert_rows([rid])
    if not rows:
        return None
    r = rows[0]
    before = before or {}
    base = _trip_key_of(r)
    trip_rows = _rows_for_base(base) if not base.startswith("req-") else [r]
    drop = _drop_no(r, trip_rows or [r]) if r.get("trip_id") or r.get("drop_sequence") else None
    did = r.get("driver_account_id") or before.get("driver_account_id")
    d = _alert_driver(did) if did else {}
    tk = _alert_truck(r.get("assigned_truck_id") or before.get("assigned_truck_id") or d.get("truck_id"))
    vendor = _alert_vendor_name(dict(r, vendor_id=r.get("vendor_id") or before.get("vendor_id")), d, tk)
    title = {"delivered": "Drop delivered", "foul_trip": "Truck request updated to Foul Trip by vendor",
             "cancelled": "Truck request Cancelled by vendor"}[atype]
    if by_user and atype in ("foul_trip", "cancelled"):
        # Changed by an internal (non-vendor) user: the header names that person.
        title = {"foul_trip": f"Truck request updated to Foul Trip by {by_user}",
                 "cancelled": f"Truck request Cancelled by {by_user}"}[atype]
    elif vendor:
        title = {"delivered": f"Drop delivered \u2014 {vendor}",
                 "foul_trip": f"Truck request updated to Foul Trip by {vendor}",
                 "cancelled": f"Truck request Cancelled by {vendor}"}[atype]
    lines = [f"{CHAT_ALERT_EMOJI[atype]} *{title}*"]
    if atype == "delivered":
        lines.append(f"*Delivered:* {_fmt_dt(r.get('end_unloading_datetime'))}")
    elif atype == "foul_trip":
        lines += [f"*Foul Trip Date:* {_fmt_d(r.get('foul_trip_date'))}",
                  f"*Foul Trip Reason:* {_v(r.get('foul_trip_reason'))}",
                  f"*Foul Trip Count Confirmation:* {_v(r.get('foul_trip_count'))}"]
    elif atype == "cancelled":
        lines.append(f"*Cancellation Date:* {_fmt_d(r.get('cancellation_date'))}")
    lines += [f"*Trip ID:* {_v(r.get('trip_id'))}",
              f"*Drop #:* {_v(drop)}",
              f"*Truck request #:* {_v(r.get('request_number'))}",
              f"*International MAWB:* {_v(r.get('international_mawb'))}",
              f"*Domestic MAWB:* {_v(r.get('domestic_mawb'))}",
              f"*Account:* {_v(r.get('account_name'))}",
              f"*Packaging:* {_v(r.get('packaging_type_name'))}",
              f"*Revised Qty:* {_v(r.get('revised_qty_alert'))}",
              f"*Origin port:* {_v(r.get('origin_port_name'))}",
              f"*Destination port:* {_v(r.get('destination_port_name'))}"]
    if atype in ("delivered", "foul_trip"):
        lines += [f"*Driver / Fleet username:* {_v(d.get('username'))}",
                  f"*Driver name:* {_v(d.get('driver_name'))}",
                  f"*Phone number:* {_v(d.get('driver_phone'))}",
                  f"*Truck plate #:* {_v(tk['plate'] or d.get('plate_number'))}",
                  f"*Truck type:* {_v(tk['type'] or d.get('truck_type_name'))}"]
    return "\n".join(lines), r.get("trip_id") or "", r.get("request_number") or ""

def _alert_override_text(base, rv_id):
    rv = _ov_review(rv_id)
    rows = _ordered(_rows_for_base(base) or [])
    if not rv or not rows:
        return None
    bags = _ov_bag_list(rv)
    lead = rows[0]
    d = _alert_driver(lead.get("driver_account_id")) if lead.get("driver_account_id") else {}
    tk = _alert_truck(lead.get("assigned_truck_id") or d.get("truck_id"))
    trip = _trip_label(base, rows)
    lines = [f"{CHAT_ALERT_EMOJI['override_request']} *Override approval needed — {len(bags)} bag(s) not on the manifest*",
             f"*Trip ID:* {trip}",
             f"*Driver / Fleet username:* {_v(d.get('username'))}",
             f"*Driver name:* {_v(d.get('driver_name'))}",
             f"*Phone number:* {_v(d.get('driver_phone'))}",
             f"*Vendor:* {_v(_alert_vendor_name(lead, d, tk))}",
             f"*Truck plate #:* {_v(tk['plate'] or d.get('plate_number'))}",
             f"*Origin port:* {_v(lead.get('origin_port_name'))}",
             f"*Truck requests:* {', '.join(str(r.get('request_number') or '') for r in rows)}",
             f"*Bags not on the manifest ({len(bags)}):* {', '.join(bags[:60])}" + (" …" if len(bags) > 60 else ""),
             "The driver cannot end the pickup scan until this is approved or rejected. "
             "Approve or reject it in the app: click the alerts bell (or Masterlist → View)."]
    return "\n".join(lines), trip, lead.get("request_number") if len(rows) == 1 else ""

def alert_override(base, rv_id):
    chat_alert(OV_ALERT, lambda: _alert_override_text(base, rv_id), {"base": base, "ref_id": rv_id})

def alert_trip(atype, base, extra_head=None):
    chat_alert(atype, lambda: _alert_trip_text(atype, base, extra_head), {"base": base})

def _alert_before(row):
    """Driver / truck / vendor of a request as they are now (before a change)."""
    row = row or {}
    return {k: row.get(k) for k in ("driver_account_id", "assigned_truck_id", "vendor_id")}

def alert_request(atype, rid, before=None, by_user=None):
    chat_alert(atype, lambda: _alert_request_text(atype, rid, before, by_user),
               {"rid": rid, "vendor_id": (before or {}).get("vendor_id")})

def _chat_log_rows(limit=200):
    if LOCAL_MODE:
        rows = list(reversed(_store.get("chat_alert_log", [])))[:limit]
    else:
        try:
            rows = db_q("SELECT * FROM chat_alert_log ORDER BY id DESC LIMIT %s", (int(limit),))
        except Exception:
            rows = []
    for r in rows:
        r["alert_label"] = CHAT_ALERT_LABEL.get(r.get("alert_type"), r.get("alert_type"))
        r["created_at"] = to_gmt8(r.get("created_at"))
    return rows

def _web_role_label(r):
    labels = clean_role_labels((_load_role_visibility_cfg() or {}).get(ROLE_LABELS_KEY))
    if r == "vendor":
        return "Vendor users (own vendor only)"
    return labels.get(r) or ROLE_LABELS_BASE.get(r, r)

def _chat_public(cfg):
    return {"configured": bool(cfg["url"]), "source": cfg["source"],
            "webhook_masked": _chat_mask(cfg["url"]),
            "env_set": bool(os.environ.get(CHAT_WEBHOOK_ENV, "").strip()),
            "enabled": cfg["enabled"],
            "web": _web_config(),
            "web_roles": [{"key": r, "label": _web_role_label(r)} for r in WEB_ALERT_ROLES],
            "types": [{"key": k, "label": lbl, "when": w, "emoji": CHAT_ALERT_EMOJI.get(k, "")} for k, lbl, w in CHAT_ALERT_TYPES]}

@app.get("/api/admin/chat-alerts", tags=["admin"])
def get_chat_alerts(request: Request):
    """Google Chat alert settings (webhook shown masked) and the latest alerts (roles with the Google Chat Alerts page)."""
    require_page(request, "chat-alerts")
    cfg = _chat_config()
    out = _chat_public(cfg)
    out["log"] = _chat_log_rows()
    return out

@app.put("/api/admin/chat-alerts", tags=["admin"])
async def set_chat_alerts(request: Request):
    """Set / remove the webhook and switch each alert on or off (roles with the Google Chat Alerts page)."""
    u = require_page(request, "chat-alerts")
    body = await request.json()
    if not isinstance(body, dict):
        raise HTTPException(400, "Invalid request")
    email = u.get("email", "")
    if body.get("clear_webhook"):
        _setting_set("chat_webhook_url", None, email)
    elif str(body.get("webhook_url") or "").strip():
        url = str(body.get("webhook_url")).strip()
        if len(url) > 1000 or not _chat_url_ok(url):
            raise HTTPException(400, "Paste the Google Chat webhook URL - it starts with https://chat.googleapis.com/v1/spaces/")
        _setting_set("chat_webhook_url", url, email)
    if isinstance(body.get("enabled"), dict):
        cur = _chat_config()["enabled"]
        for k in cur:
            if k in body["enabled"]:
                cur[k] = bool(body["enabled"][k])
        _setting_set("chat_alerts_enabled", json.dumps(cur), email)
    if isinstance(body.get("web"), dict):
        w = body["web"]
        cur = _web_config()
        if "enabled" in w:
            cur["enabled"] = bool(w["enabled"])
        if isinstance(w.get("roles"), dict):
            for k in cur["roles"]:
                v = w["roles"].get(k)
                if isinstance(v, list):
                    cur["roles"][k] = [r for r in WEB_ALERT_ROLES if r in v]
        _setting_set("web_alerts", json.dumps(cur), email)
    return _chat_public(_chat_config())

@app.post("/api/admin/chat-alerts/test", tags=["admin"])
async def test_chat_alert(request: Request):
    """Send a test message to the webhook now and report what Google Chat answered."""
    u = require_page(request, "chat-alerts")
    cfg = _chat_config()
    if not cfg["url"]:
        raise HTTPException(400, "Set the Google Chat webhook first")
    if not _chat_url_ok(cfg["url"]):
        raise HTTPException(400, "The saved webhook is not a Google Chat webhook URL")
    on = [lbl for k, lbl, _ in CHAT_ALERT_TYPES if cfg["enabled"].get(k)]
    text = (f"{CHAT_ALERT_EMOJI['test']} *Test alert — XB Special Projects Truck Booking*\nGoogle Chat alerts are connected.\n"
            f"*Sent by:* {u.get('name') or u.get('email') or '-'}\n*Sent at:* {_fmt_dt(nows())}\n"
            f"*Alerts switched on:* {', '.join(on) if on else 'none'}")
    status, detail = await run_in_threadpool(_chat_deliver, "test", text, "", "", cfg["url"])
    return {"ok": status == "sent", "status": status, "detail": detail}


# ---------------------------------------------------------------------------
# Storage Usage (master admin): database size, file storage size and the Google
# Sheet's cell count (reported by the Apps Script after each sync), with growth.
# ---------------------------------------------------------------------------
SHEET_CELL_LIMIT = 10_000_000
_STORAGE_TABLES = [
    ("truck_requests", "Truck requests", 1500),
    ("truck_request_history", "Request history (trip archive)", 1200),
    ("scan_pickup_items", "Pickup scans (one row per bag)", 200),
    ("scan_unload_items", "Unloading scans (one row per bag)", 200),
    ("request_manifests", "Manifests (bag ID lists)", 400),
    ("truck_request_attachments", "Attachment & photo records", 400),
    ("trucks", "Trucks", 400),
    ("driver_accounts", "Driver / fleet accounts", 400),
    ("vendor_rates", "Vendor rates", 600),
    ("chat_alert_log", "Google Chat alert log", 300),
    ("web_alerts", "In-website alerts", 1200),
    ("page_lock_logs", "Page access log", 300),
    ("sheet_usage_log", "Google Sheet size reports", 600),
    ("drive_backup_files", "Google Drive backup records", 300),
]
_LOCAL_TABLE = {"truck_requests": "truck_requests", "truck_request_history": "truck_request_history",
                "scan_pickup_items": "scan_pickup", "scan_unload_items": "scan_unload",
                "request_manifests": "manifests", "truck_request_attachments": "attachments",
                "trucks": "trucks", "driver_accounts": "driver_accounts", "vendor_rates": "vendor_rates",
                "chat_alert_log": "chat_alert_log", "web_alerts": "web_alerts", "page_lock_logs": "page_lock_logs",
                "sheet_usage_log": "sheet_usage_log", "drive_backup_files": "drive_backup_files"}

def _ago(days):
    return (datetime.now(_GMT8) - timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")

def _local_json_size(x):
    try:
        return len(json.dumps(x, default=str).encode("utf-8"))
    except Exception:
        return 0

def _sheet_reports(limit=400):
    if LOCAL_MODE:
        return list(_store.get("sheet_usage_log", []))[-limit:]
    try:
        rows = db_q("SELECT * FROM sheet_usage_log ORDER BY id DESC LIMIT %s", (int(limit),))
    except Exception:
        return []
    return list(reversed(rows))

def _sheet_summary():
    reps = _sheet_reports()
    if not reps:
        return {"reported": False, "limit": SHEET_CELL_LIMIT}
    last = reps[-1]
    try:
        tabs = json.loads(last.get("tabs_json") or "[]")
    except Exception:
        tabs = []
    total = int(last.get("total_cells") or 0)
    out = {"reported": True, "limit": SHEET_CELL_LIMIT, "total_cells": total,
           "used_cells": int(last.get("used_cells") or 0), "sheet_count": int(last.get("sheet_count") or 0),
           "pct": round(total * 100.0 / SHEET_CELL_LIMIT, 1), "tabs": tabs,
           "spreadsheet_name": last.get("spreadsheet_name") or "",
           "spreadsheet_url": last.get("spreadsheet_url") or "",
           "reported_at": to_gmt8(last.get("created_at")), "per_day": None, "days_left": None}
    # Growth: compare with the oldest report from the last 30 days (at least a day apart).
    try:
        t_last = datetime.strptime(str(to_gmt8(last["created_at"]))[:19], "%Y-%m-%d %H:%M:%S")
        cutoff = t_last - timedelta(days=30)
        first = next((r for r in reps if datetime.strptime(str(to_gmt8(r["created_at"]))[:19], "%Y-%m-%d %H:%M:%S") >= cutoff), None)
        if first is not None:
            t0 = datetime.strptime(str(to_gmt8(first["created_at"]))[:19], "%Y-%m-%d %H:%M:%S")
            days = (t_last - t0).total_seconds() / 86400.0
            if days >= 1:
                per_day = (total - int(first.get("total_cells") or 0)) / days
                out["per_day"] = round(per_day)
                out["since"] = to_gmt8(first["created_at"])
                if per_day > 0:
                    out["days_left"] = int(max(0, SHEET_CELL_LIMIT - total) / per_day)
    except Exception:
        pass
    return out

def _storage_usage():
    tables, estimated = [], False
    files = {"photos": {"count": 0, "bytes": 0}, "other": {"count": 0, "bytes": 0},
             "manifests": {"count": 0, "bytes": 0}}
    g = {"requests": 0, "scans": 0, "file_bytes": 0, "files": 0, "db_bytes": 0}
    if LOCAL_MODE:
        estimated = True
        for t, label, avg in _STORAGE_TABLES:
            data = _store.get(_LOCAL_TABLE[t]) or []
            n = len(data)
            tables.append({"table": t, "label": label, "rows": n, "bytes": _local_json_size(data) if n else 0})
        for a in _store["attachments"]:
            k = "photos" if str(a.get("file_type") or "").startswith("image/") else "other"
            files[k]["count"] += 1
            files[k]["bytes"] += int(a.get("file_size") or 0)
            if str(a.get("created_at") or "") >= _ago(30):
                g["files"] += 1
                g["file_bytes"] += int(a.get("file_size") or 0)
        for m in _store["manifests"]:
            files["manifests"]["count"] += 1
            files["manifests"]["bytes"] += int(m.get("file_size") or 0)
        g["requests"] = sum(1 for r in _store["truck_requests"] if str(r.get("created_at") or "") >= _ago(30))
        g["scans"] = sum(1 for s in _store["scan_pickup"] + _store["scan_unload"] if str(s.get("scanned_at") or "") >= _ago(30))
        g["db_bytes"] = g["requests"] * 2700 + g["scans"] * 200
        db_total = sum(t["bytes"] for t in tables)
    else:
        sizes = {}
        try:
            for r in db_q("""SELECT table_name AS t, COALESCE(data_length,0)+COALESCE(index_length,0) AS b
                FROM information_schema.tables WHERE table_schema = DATABASE()"""):
                sizes[str(r.get("t") or "").lower()] = int(r.get("b") or 0)
        except Exception:
            sizes = {}
        mf_json = 0
        try:
            mf_json = int((db_1("SELECT COALESCE(SUM(LENGTH(ids_json)),0) AS b FROM request_manifests") or {}).get("b") or 0)
        except Exception:
            pass
        for t, label, avg in _STORAGE_TABLES:
            try:
                n = int((db_1(f"SELECT COUNT(*) AS c FROM {t}") or {}).get("c") or 0)
            except Exception:
                continue
            b = sizes.get(t, 0)
            est = n * avg + (mf_json if t == "request_manifests" else 0)
            if not b and n:
                b, estimated = est, True
            tables.append({"table": t, "label": label, "rows": n, "bytes": b})
        listed = {t for t, _, _ in _STORAGE_TABLES}
        other = sum(b for t, b in sizes.items() if t not in listed and not t.startswith("flyway"))
        if other:
            tables.append({"table": "other", "label": "Other tables (master lists, settings, users...)", "rows": None, "bytes": other})
        db_total = sum(t["bytes"] for t in tables)
        try:
            for r in db_q("""SELECT CASE WHEN file_type LIKE 'image/%%' THEN 'photos' ELSE 'other' END AS k,
                COUNT(*) AS c, COALESCE(SUM(file_size),0) AS b FROM truck_request_attachments GROUP BY 1"""):
                files[r["k"]] = {"count": int(r.get("c") or 0), "bytes": int(r.get("b") or 0)}
            m = db_1("SELECT COUNT(*) AS c, COALESCE(SUM(file_size),0) AS b FROM request_manifests") or {}
            files["manifests"] = {"count": int(m.get("c") or 0), "bytes": int(m.get("b") or 0)}
            since = _ago(30)
            g["requests"] = int((db_1("SELECT COUNT(*) AS c FROM truck_requests WHERE created_at >= %s", (since,)) or {}).get("c") or 0)
            g["scans"] = sum(int((db_1(f"SELECT COUNT(*) AS c FROM {t} WHERE scanned_at >= %s", (since,)) or {}).get("c") or 0)
                             for t in ("scan_pickup_items", "scan_unload_items"))
            fa = db_1("SELECT COUNT(*) AS c, COALESCE(SUM(file_size),0) AS b FROM truck_request_attachments WHERE created_at >= %s", (since,)) or {}
            fm = db_1("SELECT COUNT(*) AS c, COALESCE(SUM(file_size),0) AS b, COALESCE(SUM(LENGTH(ids_json)),0) AS j FROM request_manifests WHERE created_at >= %s", (since,)) or {}
            g["files"] = int(fa.get("c") or 0) + int(fm.get("c") or 0)
            g["file_bytes"] = int(fa.get("b") or 0) + int(fm.get("b") or 0)
            g["db_bytes"] = g["requests"] * 2700 + g["scans"] * 200 + int(fm.get("j") or 0)
        except Exception:
            pass
    file_total = sum(v["bytes"] for v in files.values())
    file_count = sum(v["count"] for v in files.values())
    return {"database": {"bytes": db_total, "estimated": estimated, "tables": tables,
                         "engine": "OceanBase (Substrait, highly available, backed up)" if not LOCAL_MODE else "Local test run (no database)"},
            "files": {"bytes": file_total, "count": file_count, "breakdown": files,
                      "store": "Object storage (Google Cloud bucket)" if _obj_storage_on() else "Local folder (test run)"},
            "sheet": _sheet_summary(),
            "growth_30d": g,
            "per_year": {"db_bytes": int(g["db_bytes"] * 365 / 30), "file_bytes": int(g["file_bytes"] * 365 / 30),
                         "requests": int(g["requests"] * 365 / 30), "scans": int(g["scans"] * 365 / 30)},
            "generated_at": nows()}

@app.get("/api/admin/storage-usage", tags=["admin"])
def storage_usage(request: Request):
    """Database size, file storage size and Google Sheet cell count, with 30-day growth."""
    require_page(request, "storage-usage")
    return _storage_usage()

@app.post("/api/admin/storage-usage/check-bucket", tags=["admin"])
def storage_check_bucket(request: Request):
    """Count the files really in storage and compare with the files the app has on record."""
    require_page(request, "storage-usage")
    if LOCAL_MODE:
        tracked = len(_store["attachments"]) + len(_store["manifests"])
    else:
        tracked = int((db_1("SELECT COUNT(*) AS c FROM truck_request_attachments") or {}).get("c") or 0) + \
                  int((db_1("SELECT COUNT(*) AS c FROM request_manifests WHERE storage_path IS NOT NULL AND storage_path<>''") or {}).get("c") or 0)
    try:
        if _obj_storage_on():
            n = len(obj_storage.list_keys("attachments/"))
        else:
            d = _store["_upload"]
            n = len([f for f in os.listdir(d) if os.path.isfile(os.path.join(d, f))]) if os.path.isdir(d) else 0
    except Exception as e:
        raise HTTPException(502, f"Could not list the storage bucket ({type(e).__name__})")
    return {"objects": n, "tracked": tracked, "checked_at": nows()}

_SHEET_URL_RE = re.compile(r"^https://docs\.google\.com/spreadsheets/d/[A-Za-z0-9_-]+(/[A-Za-z0-9_#=&?/-]*)?$")

@app.post("/api/sync/sheet-usage", tags=["sync"])
async def sync_sheet_usage(request: Request):
    """Called by the Google Apps Script after each sync with the spreadsheet's size
    (rows x columns of every tab - Google counts every cell towards its 10 million limit)."""
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(400, "Send JSON")
    tabs_in = body.get("tabs") if isinstance(body, dict) else None
    if not isinstance(tabs_in, list) or not tabs_in or len(tabs_in) > 200:
        raise HTTPException(400, "tabs must be a list of 1-200 sheets")
    tabs, total, used = [], 0, 0
    def _n(x, hi):
        try:
            v = int(x)
        except (TypeError, ValueError):
            return 0
        return max(0, min(v, hi))
    for t in tabs_in:
        if not isinstance(t, dict):
            continue
        rows, cols = _n(t.get("rows"), 10_000_000), _n(t.get("cols"), 18_278)
        ur, uc = min(_n(t.get("used_rows"), 10_000_000), rows), min(_n(t.get("used_cols"), 18_278), cols)
        cells = min(rows * cols, 20_000_000)
        total += cells
        used += ur * uc
        tabs.append({"name": str(t.get("name") or "")[:100], "rows": rows, "cols": cols,
                     "cells": cells, "used_rows": ur, "used_cols": uc})
    total, used = min(total, 50_000_000), min(used, 50_000_000)
    url = str(body.get("spreadsheet_url") or "").strip()
    if not _SHEET_URL_RE.match(url):
        url = ""
    rec = {"spreadsheet_name": str(body.get("spreadsheet_name") or "")[:255], "spreadsheet_url": url[:500],
           "total_cells": total, "used_cells": used, "sheet_count": len(tabs),
           "tabs_json": json.dumps(tabs)[:60000], "created_at": nows()}
    if LOCAL_MODE:
        lst = _store.setdefault("sheet_usage_log", [])
        rec["id"] = (lst[-1]["id"] + 1) if lst else 1
        lst.append(rec)
        del lst[:-2000]
    else:
        db_i("""INSERT INTO sheet_usage_log (spreadsheet_name, spreadsheet_url, total_cells, used_cells,
            sheet_count, tabs_json, created_at) VALUES (%s,%s,%s,%s,%s,%s,%s)""",
             (rec["spreadsheet_name"], rec["spreadsheet_url"], total, used, len(tabs), rec["tabs_json"], rec["created_at"]))
        if secrets.randbelow(100) == 0:
            db_x("DELETE FROM sheet_usage_log WHERE created_at < %s", (_ago(400),))
    return {"ok": True, "total_cells": total, "limit": SHEET_CELL_LIMIT,
            "pct": round(total * 100.0 / SHEET_CELL_LIMIT, 1)}

# ---------------------------------------------------------------------------
# Google Drive backup. The Google Apps Script (Code.gs, running as the sheet owner's
# Google account) asks /api/sync/drive-backup/pending for files that are not in Drive
# yet, downloads each one with the backup key and saves it under
#   <backup folder> / <Arrived Pickup date> / <request #> /
# then reports back. A request is only backed up once the driver has tapped Arrived at
# pickup (its files wait until then). Attachments (incl. unloading photos), the manifest (Excel), the
# pickup scan manifest (after pickup scanning ends) and the unloading scan manifest
# (after unloading ends) are copied. Files deleted in the app stay in Drive.
# ---------------------------------------------------------------------------
DRIVE_KIND_LABEL = {"att": "Attachment", "mf": "Manifest", "pick": "Pickup scan manifest", "unl": "Unloading scan manifest"}
DRIVE_BATCH_FILES = 25
DRIVE_BATCH_BYTES = 120 * 1024 * 1024
DRIVE_MAX_ATTEMPTS = 8
DRIVE_RETRY_AFTER_MIN = 10
_DRIVE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{10,200}$")

def _drive_folder_id(text):
    """Folder ID from a Google Drive folder link (or the ID itself)."""
    t = str(text or "").strip()
    m = re.search(r"drive\.google\.com/(?:drive/(?:u/\d+/)?folders/|open\?id=)([A-Za-z0-9_-]+)", t)
    fid = m.group(1) if m else t
    return fid if _DRIVE_ID_RE.match(fid) else ""

def _drive_cfg():
    return {"folder_id": (_setting_get("drive_backup_folder_id") or "").strip(),
            "enabled": (_setting_get("drive_backup_enabled") or "1") == "1",
            "key_hash": _setting_get("drive_backup_key_hash") or "",
            "key_set_at": _setting_get("drive_backup_key_set_at") or "",
            "last_poll": _setting_get("drive_backup_last_poll") or "",
            "last_report": _setting_get("drive_backup_last_report") or ""}

def _drive_key_ok(request):
    got = request.headers.get("x-backup-key") or ""
    want = _drive_cfg()["key_hash"]
    if not got or not want:
        return False
    return secrets.compare_digest(hashlib.sha256(got.encode("utf-8")).hexdigest(), want)

def _drive_require_key(request):
    if not _drive_key_ok(request):
        raise HTTPException(401, "Backup key missing or wrong - copy the key from Google Drive Backup in the app into Code.gs")

def _drive_date_folder(r):
    """The request's date folder in Drive: its Arrived Pickup date (GMT+8). None while the
    driver has not arrived at pickup yet - such requests are not backed up."""
    v = r.get("arrived_pickup_datetime")
    s = str(to_gmt8(v) or "") if v else ""
    return s[:10] if re.match(r"^\d{4}-\d{2}-\d{2}", s) else None

def _drive_eligible_ids():
    """Requests whose files are backed up: those with an Arrived Pickup time."""
    if LOCAL_MODE:
        return {r["id"] for r in _store["truck_requests"] if r.get("arrived_pickup_datetime")}
    return {r["id"] for r in db_q("SELECT id FROM truck_requests WHERE arrived_pickup_datetime IS NOT NULL")}

def _drive_state():
    """{item_key: row} and {request_id: folder row} of what is in Drive."""
    if LOCAL_MODE:
        return dict(_store.setdefault("drive_backup_files", {})), dict(_store.setdefault("drive_backup_folders", {}))
    try:
        files = {r["item_key"]: r for r in db_q("SELECT * FROM drive_backup_files")}
        folders = {r["request_id"]: r for r in db_q("SELECT * FROM drive_backup_folders")}
    except Exception:
        files, folders = {}, {}
    return files, folders

def _drive_expected():
    """Every file that should be in Drive now: (key, request_id, kind, version, name, size)."""
    out = []
    if LOCAL_MODE:
        atts = [dict(a) for a in _store["attachments"]]
        mfs = [dict(m) for m in _store["manifests"]]
        reqs = {r["id"]: r for r in _store["truck_requests"]}
        scan_rows = [r for r in _store["truck_requests"] if r.get("pickup_scan_key") or r.get("unload_scan_closed_at")]
    else:
        atts = db_q("SELECT id, truck_request_id, original_filename, file_size FROM truck_request_attachments")
        mfs = db_q("SELECT id, truck_request_id, file_size, created_at FROM request_manifests")
        scan_rows = db_q("""SELECT id, request_number, trip_id, status_id, pickup_scan_key, pickup_scan_closed_at,
            unload_scan_closed_at FROM truck_requests WHERE pickup_scan_key IS NOT NULL OR unload_scan_closed_at IS NOT NULL""")
        reqs = None
    for a in atts:
        out.append(("att:%s" % a["id"], a.get("truck_request_id"), "att", "1",
                    str(a.get("original_filename") or "attachment")[:200], int(a.get("file_size") or 0)))
    for m in mfs:
        # A new upload (after Delete) is a new record: id + upload time identify the version.
        rid = m.get("truck_request_id")
        out.append(("mf:%s" % rid, rid, "mf", "%s|%s" % (m.get("id"), to_gmt8(m.get("created_at"))), None, int(m.get("file_size") or 0) * 2))
    # Pickup scan: one manifest per trip, copied into every request folder of the trip once
    # pickup scanning has ended (refreshed as drops are delivered: override bags get their drop).
    trips = {}
    for r in scan_rows:
        if r.get("pickup_scan_key"):
            trips.setdefault(_trip_key_of(r), []).append(r)
    for base, rows in trips.items():
        closed = sorted(str(to_gmt8(r.get("pickup_scan_closed_at"))) for r in rows if r.get("pickup_scan_closed_at"))
        if not closed:
            continue
        done = sum(1 for r in rows if r.get("status_id") == 4)
        for r in rows:
            out.append(("pick:%s" % r["id"], r["id"], "pick", "%s|%s" % (closed[0], done), None, 0))
    for r in scan_rows:
        if r.get("unload_scan_closed_at"):
            out.append(("unl:%s" % r["id"], r["id"], "unl", str(to_gmt8(r.get("unload_scan_closed_at"))), None, 0))
    # Only requests the driver has arrived at pickup for are backed up (the date folder
    # is the Arrived Pickup date); the others wait until then.
    ok_ids = _drive_eligible_ids()
    return [e for e in out if e[1] in ok_ids]

def _drive_requests(ids):
    ids = [i for i in set(ids) if i]
    if not ids:
        return {}
    if LOCAL_MODE:
        return {r["id"]: row2d(dict(r)) for r in _store["truck_requests"] if r["id"] in ids}
    return {r["id"]: r for r in db_q("""SELECT id, request_number, trip_id, final_call_datetime, call_datetime,
        arrived_pickup_datetime FROM truck_requests WHERE id IN %s""", ([int(i) for i in ids],))}

def _drive_file_name(kind, req, default):
    rn = str(req.get("request_number") or "request-%s" % req.get("id"))
    if kind == "mf":
        return f"{rn}-manifest.xlsx"
    if kind == "pick":
        b = trip_base(req.get("trip_id"))
        return f"{b or rn}-pickup-scan.xlsx"
    if kind == "unl":
        return f"{rn}-unloading-scan.xlsx"
    return default

def _drive_pending(limit_files=DRIVE_BATCH_FILES, limit_bytes=DRIVE_BATCH_BYTES):
    """What is not (or no longer) in Drive, grouped per request; also request folders
    whose date changed (final call set / changed) so they can be moved."""
    files, folders = _drive_state()
    exp = _drive_expected()
    now = datetime.now(_GMT8)
    todo, waiting, failed = [], 0, 0
    for key, rid, kind, ver, name, size in exp:
        cur = files.get(key)
        if cur and cur.get("status") == "done" and cur.get("version") == ver:
            continue
        if cur and cur.get("status") == "failed":
            if int(cur.get("attempts") or 0) >= DRIVE_MAX_ATTEMPTS:
                failed += 1
                continue
            try:
                t = datetime.strptime(str(to_gmt8(cur.get("updated_at")))[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=_GMT8)
                if now - t < timedelta(minutes=DRIVE_RETRY_AFTER_MIN):
                    failed += 1
                    continue
            except Exception:
                pass
        waiting += 1
        todo.append((key, rid, kind, ver, name, size, (cur or {}).get("drive_file_id") or None))
    reqs = _drive_requests([t[1] for t in todo] + list(folders.keys()))
    batch, by_rid, n, nbytes = [], {}, 0, 0
    for key, rid, kind, ver, name, size, old_id in todo:
        r = reqs.get(rid)
        if not r or not _drive_date_folder(r):
            continue
        if n >= limit_files or (n and nbytes + size > limit_bytes):
            break
        e = by_rid.get(rid)
        if e is None:
            fo = folders.get(rid) or {}
            e = {"request_id": rid, "request_number": r.get("request_number") or f"request-{rid}",
                 "date_folder": _drive_date_folder(r), "folder_id": fo.get("drive_folder_id") or None, "items": []}
            by_rid[rid] = e
            batch.append(e)
        e["items"].append({"key": key, "kind": kind, "kind_label": DRIVE_KIND_LABEL[kind], "version": ver,
                           "name": _drive_file_name(kind, r, name), "size": size, "replace_file_id": old_id,
                           "url": f"/api/sync/drive-backup/file?key={quote(key)}"})
        n += 1
        nbytes += size
    # Folders to move: already in Drive, but the request's Arrived Pickup date changed.
    # (If Arrived Pickup was cleared - e.g. the driver was removed - the folder stays put.)
    for rid, fo in folders.items():
        if rid in by_rid or len(batch) >= limit_files + 20:
            continue
        r = reqs.get(rid)
        if r and _drive_date_folder(r) and _drive_date_folder(r) != fo.get("date_folder"):
            batch.append({"request_id": rid, "request_number": r.get("request_number") or f"request-{rid}",
                          "date_folder": _drive_date_folder(r), "folder_id": fo.get("drive_folder_id"), "items": []})
    return batch, {"expected": len(exp), "waiting": waiting, "failed": failed,
                   "done": sum(1 for k, *_ in exp if (files.get(k) or {}).get("status") == "done")}

def _drive_save_file(key, rid, kind, version, name, file_id, ok_, detail):
    now = nows()
    if LOCAL_MODE:
        st = _store.setdefault("drive_backup_files", {})
        cur = st.get(key) or {}
        if ok_:
            st[key] = {"item_key": key, "request_id": rid, "kind": kind, "version": version, "file_name": name,
                       "drive_file_id": file_id, "status": "done", "detail": "", "attempts": 0, "updated_at": now}
        else:
            # Keep the version / Drive file of the last good copy, so a retry replaces it.
            st[key] = dict(cur, item_key=key, request_id=rid, kind=kind, file_name=name, status="failed",
                           detail=str(detail or "")[:500], attempts=int(cur.get("attempts") or 0) + 1, updated_at=now)
        return
    if ok_:
        db_x("""INSERT INTO drive_backup_files (item_key, request_id, kind, version, file_name, drive_file_id, status, detail, attempts, updated_at)
            VALUES (%s,%s,%s,%s,%s,%s,'done','',0,%s) ON DUPLICATE KEY UPDATE request_id=VALUES(request_id), kind=VALUES(kind),
            version=VALUES(version), file_name=VALUES(file_name), drive_file_id=VALUES(drive_file_id), status='done', detail='',
            attempts=0, updated_at=VALUES(updated_at)""", (key, rid, kind, version, name, file_id, now))
    else:
        db_x("""INSERT INTO drive_backup_files (item_key, request_id, kind, version, file_name, drive_file_id, status, detail, attempts, updated_at)
            VALUES (%s,%s,%s,NULL,%s,NULL,'failed',%s,1,%s) ON DUPLICATE KEY UPDATE status='failed', detail=VALUES(detail),
            attempts=attempts+1, updated_at=VALUES(updated_at), file_name=VALUES(file_name)""",
             (key, rid, kind, name, str(detail or "")[:500], now))

def _drive_save_folder(rid, folder_id, date_folder):
    now = nows()
    if LOCAL_MODE:
        _store.setdefault("drive_backup_folders", {})[rid] = {"request_id": rid, "drive_folder_id": folder_id,
                                                              "date_folder": date_folder, "updated_at": now}
        return
    db_x("""INSERT INTO drive_backup_folders (request_id, drive_folder_id, date_folder, updated_at) VALUES (%s,%s,%s,%s)
        ON DUPLICATE KEY UPDATE drive_folder_id=VALUES(drive_folder_id), date_folder=VALUES(date_folder), updated_at=VALUES(updated_at)""",
         (rid, folder_id, date_folder, now))

@app.get("/api/sync/drive-backup/pending", tags=["sync"])
def drive_backup_pending(request: Request):
    """For the Apps Script: the next files to copy into Google Drive (backup key required)."""
    _drive_require_key(request)
    cfg = _drive_cfg()
    _setting_set("drive_backup_last_poll", nows(), "google-apps-script")
    if not cfg["enabled"] or not cfg["folder_id"]:
        return {"enabled": cfg["enabled"], "root_folder_id": cfg["folder_id"], "batch": [], "stats": {}}
    batch, stats = _drive_pending()
    return {"enabled": True, "root_folder_id": cfg["folder_id"], "batch": batch, "stats": stats}

@app.get("/api/sync/drive-backup/file", tags=["sync"])
def drive_backup_file(request: Request, key: str = ""):
    """For the Apps Script: one file to copy (same file the app's download gives)."""
    _drive_require_key(request)
    m = re.fullmatch(r"(att|mf|pick|unl):(\d+)", key or "")
    if not m:
        raise HTTPException(400, "Unknown file")
    kind, n = m.group(1), int(m.group(2))
    if kind == "att":
        att = next((a for a in _store["attachments"] if a["id"] == n), None) if LOCAL_MODE else \
            db_1("SELECT * FROM truck_request_attachments WHERE id=%s", (n,))
        if not att:
            raise HTTPException(404, "Attachment no longer exists")
        return _att_file_response(att)
    if kind == "mf":
        return _sync_call(lambda req: download_manifest(n, req, "xlsx"))
    req_row = _drive_requests([n]).get(n)
    if not req_row:
        raise HTTPException(404, "Request no longer exists")
    if kind == "pick":
        return _sync_call(lambda req: download_pickup_scan(_trip_key_of(req_row), req, "xlsx"))
    return _sync_call(lambda req: download_unload_scan(n, req, "xlsx"))

@app.post("/api/sync/drive-backup/report", tags=["sync"])
async def drive_backup_report(request: Request):
    """For the Apps Script: which files were saved in Drive (or failed) and the request folders."""
    _drive_require_key(request)
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(400, "Send JSON")
    if not isinstance(body, dict):
        raise HTTPException(400, "Send JSON")
    nf = nfi = 0
    for f in (body.get("folders") or [])[:500]:
        try:
            rid = int(f.get("request_id"))
        except (TypeError, ValueError, AttributeError):
            continue
        fid, dfol = str(f.get("folder_id") or ""), str(f.get("date_folder") or "")[:16]
        if _DRIVE_ID_RE.match(fid) and dfol:
            _drive_save_folder(rid, fid, dfol)
            nf += 1
    for f in (body.get("files") or [])[:500]:
        if not isinstance(f, dict):
            continue
        key = str(f.get("key") or "")
        m = re.fullmatch(r"(att|mf|pick|unl):(\d+)", key)
        if not m:
            continue
        try:
            rid = int(f.get("request_id"))
        except (TypeError, ValueError):
            continue
        ok_ = bool(f.get("ok"))
        fid = str(f.get("file_id") or "")
        if ok_ and not _DRIVE_ID_RE.match(fid):
            ok_, f["detail"] = False, "Drive did not return a file ID"
        _drive_save_file(key, rid, m.group(1), str(f.get("version") or "")[:255], str(f.get("name") or "")[:255],
                         fid if ok_ else None, ok_, f.get("detail"))
        nfi += 1
    _setting_set("drive_backup_last_report", nows(), "google-apps-script")
    return {"ok": True, "folders": nf, "files": nfi}

def _drive_current_links():
    """{item_key: Google Drive link} for files whose current version is in Drive."""
    try:
        files, _ = _drive_state()
        if not files:
            return {}
        cur = {k: ver for k, _rid, _kind, ver, _n, _s in _drive_expected()}
    except Exception:
        return {}
    return {k: f"https://drive.google.com/file/d/{r['drive_file_id']}/view" for k, r in files.items()
            if r.get("status") == "done" and r.get("drive_file_id") and k in cur and r.get("version") == cur[k]}

def _drive_recent(limit=150):
    files, folders = _drive_state()
    rows = sorted(files.values(), key=lambda r: str(r.get("updated_at") or ""), reverse=True)[:limit]
    reqs = _drive_requests([r.get("request_id") for r in rows])
    out = []
    for r in rows:
        rq = reqs.get(r.get("request_id")) or {}
        fo = folders.get(r.get("request_id")) or {}
        out.append({"updated_at": to_gmt8(r.get("updated_at")), "request_number": rq.get("request_number") or "",
                    "kind": DRIVE_KIND_LABEL.get(r.get("kind"), r.get("kind")), "file_name": r.get("file_name") or "",
                    "status": r.get("status"), "detail": r.get("detail") or "", "attempts": int(r.get("attempts") or 0),
                    "date_folder": fo.get("date_folder") or "",
                    "folder_url": f"https://drive.google.com/drive/folders/{fo['drive_folder_id']}" if fo.get("drive_folder_id") else "",
                    "file_url": f"https://drive.google.com/file/d/{r['drive_file_id']}/view" if r.get("drive_file_id") and r.get("status") == "done" else ""})
    return out

def _drive_public():
    cfg = _drive_cfg()
    _, stats = _drive_pending(limit_files=0)
    return {"folder_id": cfg["folder_id"],
            "folder_url": f"https://drive.google.com/drive/folders/{cfg['folder_id']}" if cfg["folder_id"] else "",
            "enabled": cfg["enabled"], "key_set": bool(cfg["key_hash"]), "key_set_at": to_gmt8(cfg["key_set_at"]) if cfg["key_set_at"] else "",
            "last_poll": to_gmt8(cfg["last_poll"]) if cfg["last_poll"] else "",
            "last_report": to_gmt8(cfg["last_report"]) if cfg["last_report"] else "",
            "stats": stats, "recent": _drive_recent()}

@app.get("/api/admin/drive-backup", tags=["admin"])
def get_drive_backup(request: Request):
    """Google Drive backup settings, progress and the latest files (roles with the Google Drive Backup page)."""
    require_page(request, "drive-backup")
    return _drive_public()

@app.put("/api/admin/drive-backup", tags=["admin"])
async def set_drive_backup(request: Request):
    """Set the backup folder (link or ID) and switch the backup on / off (roles with the Google Drive Backup page)."""
    u = require_page(request, "drive-backup")
    body = await request.json()
    if not isinstance(body, dict):
        raise HTTPException(400, "Invalid request")
    if "folder" in body:
        fid = _drive_folder_id(body.get("folder"))
        if not fid:
            raise HTTPException(400, "Paste the Google Drive folder link - it looks like https://drive.google.com/drive/folders/...")
        _setting_set("drive_backup_folder_id", fid, u.get("email", ""))
    if "enabled" in body:
        _setting_set("drive_backup_enabled", "1" if body.get("enabled") else "0", u.get("email", ""))
    return _drive_public()

@app.post("/api/admin/drive-backup/key", tags=["admin"])
def new_drive_backup_key(request: Request):
    """Make a new backup key for Code.gs. It is shown once; the old key stops working."""
    u = require_page(request, "drive-backup")
    key = "spb_" + secrets.token_urlsafe(30)
    _setting_set("drive_backup_key_hash", hashlib.sha256(key.encode("utf-8")).hexdigest(), u.get("email", ""))
    _setting_set("drive_backup_key_set_at", nows(), u.get("email", ""))
    return {"key": key}

@app.post("/api/admin/drive-backup/retry", tags=["admin"])
def retry_drive_backup(request: Request):
    """Try every failed file again on the next run."""
    require_page(request, "drive-backup")
    if LOCAL_MODE:
        n = 0
        for r in _store.setdefault("drive_backup_files", {}).values():
            if r.get("status") == "failed":
                r["attempts"] = 0
                r["updated_at"] = "2000-01-01 00:00:00"
                n += 1
        return {"ok": True, "reset": n}
    n = db_x("UPDATE drive_backup_files SET attempts=0, updated_at='2000-01-01 00:00:00' WHERE status='failed'")
    return {"ok": True, "reset": n}

GUIDE_IMG_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "guide")

@app.get("/guide/{name}", include_in_schema=False)
def guide_image(name: str):
    """Screenshots used by the User Guide page (static/guide/*.jpg|png|webp)."""
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*\.(jpg|png|webp)", name or ""):
        raise HTTPException(404, "Not found")
    path = os.path.join(GUIDE_IMG_DIR, name)
    if not os.path.isfile(path):
        raise HTTPException(404, "Not found")
    media = {"jpg": "image/jpeg", "png": "image/png", "webp": "image/webp"}[name.rsplit(".", 1)[1]]
    return FileResponse(path, media_type=media, headers={"Cache-Control": "no-cache"})

VENDOR_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "vendor")
# Third-party files served by the app itself (versioned names, so they can be cached for good).
# ZXing-C++ (zxing-wasm 3.1.6, MIT): the barcode reader the Scanning App's camera uses.
VENDOR_FILES = {"zxing-reader-3.1.6.js": "text/javascript; charset=utf-8",
                "zxing_reader-3.1.6.wasm": "application/wasm"}

@app.get("/vendor/{name}", include_in_schema=False)
def vendor_file(name: str):
    media = VENDOR_FILES.get(name or "")
    path = os.path.join(VENDOR_DIR, name) if media else ""
    if not media or not os.path.isfile(path):
        raise HTTPException(404, "Not found")
    return FileResponse(path, media_type=media, headers={"Cache-Control": "public, max-age=31536000, immutable",
                                                         "X-Content-Type-Options": "nosniff"})

INDEX_HTML_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "index.html")

def _app_build():
    """Short fingerprint of the deployed page: changes whenever a new version is deployed."""
    try:
        with open(INDEX_HTML_PATH, "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()[:12]
    except OSError:
        return "unknown"

APP_BUILD = _app_build()
NO_STORE = {"Cache-Control": "no-store, max-age=0", "Pragma": "no-cache"}

@app.get("/api/app-version", tags=["system"])
def app_version():
    """Open pages compare this with the version they were loaded with, and offer a reload."""
    return JSONResponse({"build": APP_BUILD}, headers=NO_STORE)

@app.get("/", response_class=HTMLResponse, include_in_schema=False)
def homepage():
    try:
        with open(INDEX_HTML_PATH, "r", encoding="utf-8") as f:
            html = f.read()
    except FileNotFoundError:
        return HTMLResponse("<h1>Frontend not found</h1>", headers=NO_STORE)
    # Never cached: after a deploy the next page load is always the new version.
    return HTMLResponse(html.replace("__APP_BUILD__", APP_BUILD), headers=NO_STORE)
