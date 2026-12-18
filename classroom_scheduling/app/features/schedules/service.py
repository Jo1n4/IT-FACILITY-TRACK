from calendar import monthrange
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from sqlalchemy import and_, inspect, text
from sqlalchemy.orm import Session

from app.features.schedules.models import Reservation
from app.features.schedules.schemas import ReservationCreateSchema, normalize_subject_code
from app.features.users.models import RequestStatus


def get_manila_now() -> datetime:
    """Returns current naive datetime in Asia/Manila (UTC+8)."""
    try:
        return datetime.now(ZoneInfo("Asia/Manila")).replace(tzinfo=None)
    except ZoneInfoNotFoundError:
        return datetime.now(timezone(timedelta(hours=8))).replace(tzinfo=None)


def format_manila_dt_12h(dt_val: datetime | None) -> str:
    """Formats a stored timestamp into Asia/Manila 12-hour date & time (e.g., Dec 01, 2026 · 09:05 PM)."""
    if not dt_val:
        return "—"
    try:
        manila_dt = dt_val.replace(tzinfo=timezone.utc).astimezone(ZoneInfo("Asia/Manila")).replace(tzinfo=None)
    except ZoneInfoNotFoundError:
        manila_dt = dt_val + timedelta(hours=8)
    date_part = manila_dt.strftime("%b %d, %Y")
    time_part = manila_dt.strftime("%I:%M %p").lstrip("0")
    return f"{date_part} · {time_part}"


def format_manila_time_12h(dt_val: datetime | None) -> str:
    """Formats a stored timestamp into Asia/Manila 12-hour time only (e.g., 09:05 PM)."""
    if not dt_val:
        return "—"
    try:
        manila_dt = dt_val.replace(tzinfo=timezone.utc).astimezone(ZoneInfo("Asia/Manila")).replace(tzinfo=None)
    except ZoneInfoNotFoundError:
        manila_dt = dt_val + timedelta(hours=8)
    return manila_dt.strftime("%I:%M %p").lstrip("0")


def format_slot_range_12h(start_t: time, end_t: time) -> str:
    """Formats a start/end time range into 12-hour format (e.g., 1:00 PM – 2:00 PM)."""
    s_str = datetime.combine(date.today(), start_t).strftime("%I:%M %p").lstrip("0")
    e_str = datetime.combine(date.today(), end_t).strftime("%I:%M %p").lstrip("0")
    return f"{s_str} – {e_str}"


def is_slot_in_past(target_date: date, slot_start: time, now_manila: datetime | None = None) -> bool:
    """Returns True if the date or slot start time has already passed."""
    now = now_manila or get_manila_now()
    slot_start_dt = datetime.combine(target_date, slot_start)
    return slot_start_dt <= now


def ensure_schedule_columns(db: Session) -> None:
    """Safely adds newer columns to existing SQLite tables and normalizes 1:00 PM afternoon class starts."""
    try:
        inspector = inspect(db.bind)
        tables = set(inspector.get_table_names())

        if "classrooms" in tables:
            room_cols = {col["name"] for col in inspector.get_columns("classrooms")}
            if "room_name" not in room_cols:
                db.execute(text("ALTER TABLE classrooms ADD COLUMN room_name VARCHAR(50)"))
                db.commit()
                if "room_code" in room_cols:
                    db.execute(text("UPDATE classrooms SET room_name = room_code WHERE room_name IS NULL"))
                    db.commit()
                db.execute(text("UPDATE classrooms SET room_name = 'Room ' || id WHERE room_name IS NULL OR room_name = ''"))
                db.commit()

            if "location" not in room_cols:
                db.execute(text("ALTER TABLE classrooms ADD COLUMN location VARCHAR(150) DEFAULT ''"))
                db.commit()
                if "building" in room_cols:
                    db.execute(text("UPDATE classrooms SET location = building WHERE location IS NULL OR location = ''"))
                    db.commit()

        if "reservations" in tables:
            res_cols = {col["name"] for col in inspector.get_columns("reservations")}
            if "rejection_reason" not in res_cols:
                db.execute(text("ALTER TABLE reservations ADD COLUMN rejection_reason VARCHAR(255)"))
                db.commit()
            if "decided_at" not in res_cols:
                db.execute(text("ALTER TABLE reservations ADD COLUMN decided_at DATETIME"))
                db.commit()
            if "is_evsu_official" not in res_cols:
                db.execute(text("ALTER TABLE reservations ADD COLUMN is_evsu_official BOOLEAN DEFAULT 0 NOT NULL"))
                db.commit()
            if "semester_label" not in res_cols:
                db.execute(text("ALTER TABLE reservations ADD COLUMN semester_label VARCHAR(64)"))
                db.commit()
            if "instructor_name" not in res_cols:
                db.execute(text("ALTER TABLE reservations ADD COLUMN instructor_name VARCHAR(255)"))
                db.commit()
            if "supporting_doc" not in res_cols:
                db.execute(text("ALTER TABLE reservations ADD COLUMN supporting_doc VARCHAR(255)"))
                db.commit()

            # Snap any previously imported official EVSU afternoon classes (e.g., 12:45 PM) to 1:00 PM
            db.execute(
                text(
                    "UPDATE reservations "
                    "SET start_time = '13:00:00' "
                    "WHERE is_evsu_official = 1 "
                    "AND start_time > '12:00:00' AND start_time < '13:00:00' "
                    "AND end_time > '13:00:00'"
                )
            )
            db.commit()
    except Exception:
        db.rollback()


def _get_classroom_table_cols(db: Session) -> set[str]:
    """Returns existing column names on the classrooms table."""
    try:
        inspector = inspect(db.bind)
        if "classrooms" in set(inspector.get_table_names()):
            return {col["name"] for col in inspector.get_columns("classrooms")}
    except Exception:
        pass
    return {"id", "room_name", "capacity", "location"}


def _pick_column(cols: set[str], candidates: list[str]) -> str | None:
    for col in candidates:
        if col in cols:
            return col
    return None


def _fetch_all_classrooms_raw(db: Session) -> list[dict]:
    """Reads classrooms using whichever column names exist in SQLite."""
    cols = _get_classroom_table_cols(db)
    name_expr = _pick_column(cols, ["room_name", "room_code", "name"])
    loc_expr = _pick_column(cols, ["location", "building"])
    cap_expr = _pick_column(cols, ["capacity"])

    select_parts = ["id"]
    select_parts.append(f"{name_expr} AS room_label" if name_expr else "NULL AS room_label")
    select_parts.append(f"{cap_expr} AS capacity" if cap_expr else "40 AS capacity")
    select_parts.append(f"{loc_expr} AS loc_label" if loc_expr else "'' AS loc_label")

    rows = db.execute(text(f"SELECT {', '.join(select_parts)} FROM classrooms ORDER BY id ASC")).fetchall()
    return [
        {
            "id": r.id,
            "room_name": r.room_label or f"Room {r.id}",
            "capacity": r.capacity if r.capacity is not None else 40,
            "location": r.loc_label or "",
        }
        for r in rows
    ]


def _get_imported_instructor_names(db: Session, target_date: date) -> dict[int, str]:
    """Fetches imported instructor_name values directly from reservations for target_date."""
    try:
        rows = db.execute(
            text(
                "SELECT id, instructor_name FROM reservations "
                "WHERE reservation_date LIKE :d_prefix "
                "AND instructor_name IS NOT NULL AND TRIM(instructor_name) != ''"
            ),
            {"d_prefix": f"{target_date.isoformat()}%"},
        ).fetchall()
        return {int(r[0]): str(r[1]).strip() for r in rows}
    except Exception:
        return {}


def _resolve_booking_instructor_name(res: Reservation, imported_names: dict[int, str]) -> str:
    if res.id in imported_names:
        return imported_names[res.id]
    col_val = (getattr(res, "instructor_name", None) or "").strip()
    if col_val:
        return col_val
    if res.instructor and res.instructor.full_name:
        return res.instructor.full_name
    return "EVSU Faculty"


def seed_classrooms(db: Session) -> None:
    """Ensures schedule columns exist and deletes default placeholder rooms (Room 1..6) so only imported rooms remain."""
    ensure_schedule_columns(db)
    cols = _get_classroom_table_cols(db)
    name_col = _pick_column(cols, ["room_name", "room_code", "name"])

    if not name_col:
        return

    default_labels = {"ROOM 1", "ROOM 2", "ROOM 3", "ROOM 4", "ROOM 5", "ROOM 6"}
    rows = db.execute(text(f"SELECT id, {name_col} FROM classrooms")).fetchall()
    for r in rows:
        r_id, r_label = r[0], (r[1] or "").strip().upper()
        if r_label in default_labels:
            db.execute(text("DELETE FROM reservations WHERE classroom_id = :cid"), {"cid": r_id})
            db.execute(text("DELETE FROM classrooms WHERE id = :cid"), {"cid": r_id})
    db.commit()


seed_initial_classrooms_and_schedules = seed_classrooms


def get_booked_dates_for_month(db: Session, year: int, month: int) -> list[str]:
    """Returns ISO date strings in a month that have at least one approved reservation."""
    ensure_schedule_columns(db)
    last_day = monthrange(year, month)[1]
    start_dt = date(year, month, 1)
    end_dt = date(year, month, last_day)

    rows = (
        db.query(Reservation.reservation_date)
        .filter(
            Reservation.status == RequestStatus.APPROVED,
            Reservation.reservation_date >= start_dt,
            Reservation.reservation_date <= end_dt,
        )
        .distinct()
        .all()
    )
    return sorted([r[0].isoformat() for r in rows])


def get_all_rooms_daily_schedule(db: Session, target_date: date) -> list[dict]:
    """Returns all rooms' approved schedules (both EVSU official and instructor-booked) for a given date."""
    ensure_schedule_columns(db)
    rooms = _fetch_all_classrooms_raw(db)
    imported_names = _get_imported_instructor_names(db, target_date)
    approved = (
        db.query(Reservation)
        .filter(
            Reservation.reservation_date == target_date,
            Reservation.status == RequestStatus.APPROVED,
        )
        .order_by(Reservation.start_time.asc())
        .all()
    )

    by_room: dict[int, list[Reservation]] = {}
    for item in approved:
        by_room.setdefault(item.classroom_id, []).append(item)

    result = []
    for room in rooms:
        room_items = by_room.get(room["id"], [])
        result.append(
            {
                "id": room["id"],
                "room_name": room["room_name"],
                "capacity": room["capacity"],
                "location": room["location"],
                "schedules": [
                    {
                        "id": r.id,
                        "start_time": r.start_time.strftime("%H:%M"),
                        "end_time": r.end_time.strftime("%H:%M"),
                        "time_label": format_slot_range_12h(r.start_time, r.end_time),
                        "subject_code": normalize_subject_code(r.subject_code),
                        "purpose": r.purpose,
                        "instructor_name": _resolve_booking_instructor_name(r, imported_names),
                        "is_evsu_official": bool(getattr(r, "is_evsu_official", False)),
                        "semester_label": getattr(r, "semester_label", None) or "",
                    }
                    for r in room_items
                ],
            }
        )
    return result


def _time_to_mins(t_val: time) -> int:
    return t_val.hour * 60 + t_val.minute


def _mins_to_time(total_mins: int) -> time:
    clamped = max(0, min(23 * 60 + 59, total_mins))
    return time(clamped // 60, clamped % 60)


def get_all_rooms_hourly_availability(
    db: Session,
    target_date: date,
    current_user_id: int | None = None,
) -> list[dict]:
    """
    Returns the full timeline (7:00 AM - 9:00 PM) for every room matching the exact
    class blocks from the imported schedule while exposing all blank/vacant time gaps
    (including a single unified 12:00 PM – 1:00 PM Lunch Time slot) as reservable open slots.
    """
    ensure_schedule_columns(db)
    now_manila = get_manila_now()
    rooms = _fetch_all_classrooms_raw(db)
    imported_names = _get_imported_instructor_names(db, target_date)

    active_reservations = (
        db.query(Reservation)
        .filter(
            Reservation.reservation_date == target_date,
            Reservation.status.in_([RequestStatus.APPROVED, RequestStatus.PENDING]),
        )
        .order_by(Reservation.start_time.asc(), Reservation.end_time.asc())
        .all()
    )

    by_room: dict[int, list[Reservation]] = {}
    for item in active_reservations:
        by_room.setdefault(item.classroom_id, []).append(item)

    day_start_mins = 7 * 60     # 7:00 AM (420)
    lunch_start_mins = 12 * 60  # 12:00 PM (720)
    lunch_end_mins = 13 * 60    # 1:00 PM (780)
    day_end_mins = 21 * 60      # 9:00 PM (1260)

    def _emit_vacant_gap(
        gap_s_mins: int,
        gap_e_mins: int,
        other_pendings: list[Reservation],
        slots_out: list[dict],
    ) -> int:
        if gap_e_mins <= gap_s_mins:
            return 0

        def _count_competing(s_m: int, e_m: int) -> int:
            cnt = 0
            for p in other_pendings:
                if _time_to_mins(p.start_time) < e_m and _time_to_mins(p.end_time) > s_m:
                    cnt += 1
            return cnt

        def _append_gap_segment(
            seg_s: int,
            seg_e: int,
            passed_flag: bool,
            is_lunch_slot: bool = False,
        ) -> None:
            if seg_e <= seg_s:
                return
            st = _mins_to_time(seg_s)
            et = _mins_to_time(seg_e)
            base_label = format_slot_range_12h(st, et)
            slot_label = f"{base_label} · Lunch Time" if is_lunch_slot else base_label
            slots_out.append(
                {
                    "start_time": st.strftime("%H:%M"),
                    "end_time": et.strftime("%H:%M"),
                    "label": slot_label,
                    "is_available": True,
                    "is_passed": passed_flag,
                    "is_evsu_official": False,
                    "is_lunch": is_lunch_slot,
                    "booking_status": None,
                    "pending_count": _count_competing(seg_s, seg_e),
                    "subject_code": None,
                    "purpose": None,
                    "instructor_name": None,
                    "semester_label": "",
                }
            )

        def _emit_regular_segment(seg_s: int, seg_e: int) -> int:
            if seg_e <= seg_s:
                return 0
            if target_date < now_manila.date():
                _append_gap_segment(seg_s, seg_e, True, is_lunch_slot=False)
                return 0
            if target_date > now_manila.date():
                _append_gap_segment(seg_s, seg_e, False, is_lunch_slot=False)
                return 1

            now_mins = now_manila.hour * 60 + now_manila.minute
            next_quarter_mins = ((now_mins // 15) + 1) * 15

            if next_quarter_mins <= seg_s:
                _append_gap_segment(seg_s, seg_e, False, is_lunch_slot=False)
                return 1
            if next_quarter_mins >= seg_e:
                _append_gap_segment(seg_s, seg_e, True, is_lunch_slot=False)
                return 0

            _append_gap_segment(seg_s, next_quarter_mins, True, is_lunch_slot=False)
            _append_gap_segment(next_quarter_mins, seg_e, False, is_lunch_slot=False)
            return 1

        def _emit_lunch_segment(seg_s: int, seg_e: int) -> int:
            """Keeps Lunch Time (12:00 PM – 1:00 PM) as one single unsplit reservable slot."""
            if seg_e <= seg_s:
                return 0
            if target_date < now_manila.date():
                passed_flag = True
            elif target_date > now_manila.date():
                passed_flag = False
            else:
                now_mins = now_manila.hour * 60 + now_manila.minute
                passed_flag = now_mins >= seg_e

            _append_gap_segment(seg_s, seg_e, passed_flag, is_lunch_slot=True)
            return 0 if passed_flag else 1

        open_count = 0
        if gap_e_mins <= lunch_start_mins or gap_s_mins >= lunch_end_mins:
            open_count += _emit_regular_segment(gap_s_mins, gap_e_mins)
        else:
            if gap_s_mins < lunch_start_mins:
                open_count += _emit_regular_segment(gap_s_mins, lunch_start_mins)
            l_s = max(gap_s_mins, lunch_start_mins)
            l_e = min(gap_e_mins, lunch_end_mins)
            open_count += _emit_lunch_segment(l_s, l_e)
            if gap_e_mins > lunch_end_mins:
                open_count += _emit_regular_segment(lunch_end_mins, gap_e_mins)

        return open_count

    result = []
    for room in rooms:
        room_bookings = by_room.get(room["id"], [])
        locked_bookings: list[Reservation] = []
        other_pending_bookings: list[Reservation] = []

        for b in room_bookings:
            if b.status == RequestStatus.APPROVED:
                locked_bookings.append(b)
            elif b.status == RequestStatus.PENDING:
                if current_user_id is not None and b.instructor_id == current_user_id:
                    locked_bookings.append(b)
                else:
                    other_pending_bookings.append(b)

        locked_bookings.sort(key=lambda x: (_time_to_mins(x.start_time), _time_to_mins(x.end_time)))

        slots: list[dict] = []
        open_slots_count = 0
        cursor_mins = day_start_mins

        for b in locked_bookings:
            b_s = max(day_start_mins, _time_to_mins(b.start_time))
            b_e = min(day_end_mins, _time_to_mins(b.end_time))
            if b_e <= b_s:
                continue

            if b_s > cursor_mins:
                open_slots_count += _emit_vacant_gap(cursor_mins, b_s, other_pending_bookings, slots)

            is_evsu = bool(getattr(b, "is_evsu_official", False))
            booking_status = (
                "evsu_official"
                if (b.status == RequestStatus.APPROVED and is_evsu)
                else ("approved" if b.status == RequestStatus.APPROVED else "own_pending")
            )
            st = _mins_to_time(b_s)
            et = _mins_to_time(b_e)
            slots.append(
                {
                    "id": b.id,
                    "start_time": st.strftime("%H:%M"),
                    "end_time": et.strftime("%H:%M"),
                    "label": format_slot_range_12h(st, et),
                    "is_available": False,
                    "is_passed": is_slot_in_past(target_date, st, now_manila),
                    "is_evsu_official": is_evsu,
                    "is_lunch": False,
                    "booking_status": booking_status,
                    "pending_count": 0,
                    "subject_code": normalize_subject_code(b.subject_code),
                    "purpose": b.purpose,
                    "instructor_name": _resolve_booking_instructor_name(b, imported_names),
                    "semester_label": getattr(b, "semester_label", None) or "",
                }
            )
            cursor_mins = max(cursor_mins, b_e)

        if cursor_mins < day_end_mins:
            open_slots_count += _emit_vacant_gap(cursor_mins, day_end_mins, other_pending_bookings, slots)

        result.append(
            {
                "id": room["id"],
                "room_name": room["room_name"],
                "capacity": room["capacity"],
                "open_hours_count": open_slots_count,
                "open_slots_count": open_slots_count,
                "slots": slots,
            }
        )
    return result


def has_schedule_conflict(
    db: Session,
    classroom_id: int,
    reservation_date: date,
    start_time: time,
    end_time: time,
    exclude_id: int | None = None,
) -> bool:
    query = db.query(Reservation).filter(
        Reservation.classroom_id == classroom_id,
        Reservation.reservation_date == reservation_date,
        Reservation.status == RequestStatus.APPROVED,
        and_(Reservation.start_time < end_time, Reservation.end_time > start_time),
    )
    if exclude_id is not None:
        query = query.filter(Reservation.id != exclude_id)
    return query.first() is not None


def has_instructor_pending_conflict(
    db: Session,
    instructor_id: int,
    classroom_id: int,
    reservation_date: date,
    start_time: time,
    end_time: time,
) -> bool:
    """Checks if the same instructor already has a pending request for this overlapping room and time."""
    return (
        db.query(Reservation)
        .filter(
            Reservation.instructor_id == instructor_id,
            Reservation.classroom_id == classroom_id,
            Reservation.reservation_date == reservation_date,
            Reservation.status == RequestStatus.PENDING,
            and_(Reservation.start_time < end_time, Reservation.end_time > start_time),
        )
        .first()
        is not None
    )


def create_reservation_request(
    db: Session,
    instructor_id: int,
    payload: ReservationCreateSchema,
) -> tuple[bool, str]:
    ensure_schedule_columns(db)
    now_manila = get_manila_now()
    if is_slot_in_past(payload.reservation_date, payload.start_time, now_manila):
        return False, "Cannot request a schedule for a date or time that has already passed."

    if has_schedule_conflict(
        db,
        payload.classroom_id,
        payload.reservation_date,
        payload.start_time,
        payload.end_time,
    ):
        return False, "Selected time slot conflicts with an official EVSU class or approved reservation."

    if has_instructor_pending_conflict(
        db,
        instructor_id,
        payload.classroom_id,
        payload.reservation_date,
        payload.start_time,
        payload.end_time,
    ):
        return False, "You already have a pending reservation request for this room and time slot."

    new_res = Reservation(
        classroom_id=payload.classroom_id,
        instructor_id=instructor_id,
        reservation_date=payload.reservation_date,
        start_time=payload.start_time,
        end_time=payload.end_time,
        subject_code=normalize_subject_code(payload.subject_code),
        purpose=payload.purpose,
        supporting_doc=payload.supporting_doc,
        status=RequestStatus.PENDING,
        is_evsu_official=False,
    )
    db.add(new_res)
    db.commit()
    label = new_res.subject_code or new_res.purpose
    return True, f"Reservation request for {label} submitted and awaiting Master Admin approval."


def cancel_reservation_request(db: Session, reservation_id: int, instructor_id: int) -> tuple[bool, str]:
    """
    Allows an instructor to cancel a PENDING request or forfeit an APPROVED request.
    Official EVSU semester schedules cannot be canceled or forfeited.
    """
    ensure_schedule_columns(db)
    res = (
        db.query(Reservation)
        .filter(
            Reservation.id == reservation_id,
            Reservation.instructor_id == instructor_id,
        )
        .first()
    )
    if not res:
        return False, "Reservation request not found."

    if getattr(res, "is_evsu_official", False):
        return False, "Official EVSU semester schedules cannot be canceled or forfeited."

    if res.status == RequestStatus.PENDING:
        db.delete(res)
        db.commit()
        return True, "Your pending reservation request has been canceled."

    if res.status == RequestStatus.APPROVED:
        res.status = RequestStatus.REJECTED
        res.rejection_reason = "Forfeited by Instructor"
        res.decided_at = datetime.utcnow()
        db.commit()
        return True, "Approved reservation has been forfeited and the room is now open."

    return False, "This reservation request can no longer be canceled."


def void_approved_reservation(db: Session, reservation_id: int) -> tuple[bool, str]:
    """Allows Master Admin to void an instructor reservation, while protecting EVSU official schedules."""
    ensure_schedule_columns(db)
    res = db.query(Reservation).filter(Reservation.id == reservation_id).first()
    if not res:
        return False, "Reservation not found."
    if getattr(res, "is_evsu_official", False):
        return False, "Official EVSU system-generated semester schedules cannot be voided."
    if res.status != RequestStatus.APPROVED:
        return False, "Only approved reservations can be voided."

    res.status = RequestStatus.REJECTED
    res.rejection_reason = "Voided by Master Admin"
    res.decided_at = datetime.utcnow()
    db.commit()
    return True, "Approved reservation has been voided by Master Admin and the room is now open."


def decide_reservation(db: Session, reservation_id: int, approve: bool) -> tuple[bool, str]:
    ensure_schedule_columns(db)
    res = db.query(Reservation).filter(Reservation.id == reservation_id).first()
    if not res or res.status != RequestStatus.PENDING:
        return False, "Reservation request not found or already processed."

    now_utc = datetime.utcnow()

    if not approve:
        res.status = RequestStatus.REJECTED
        res.rejection_reason = "Rejected by Master Administrator"
        res.decided_at = now_utc
        db.commit()
        return True, "Reservation request rejected."

    if has_schedule_conflict(
        db,
        res.classroom_id,
        res.reservation_date,
        res.start_time,
        res.end_time,
        exclude_id=res.id,
    ):
        return False, "Cannot approve: Room is already occupied by an official EVSU schedule or approved booking."

    res.status = RequestStatus.APPROVED
    res.rejection_reason = None
    res.decided_at = now_utc

    competing_requests = (
        db.query(Reservation)
        .filter(
            Reservation.id != res.id,
            Reservation.classroom_id == res.classroom_id,
            Reservation.reservation_date == res.reservation_date,
            Reservation.status == RequestStatus.PENDING,
            and_(Reservation.start_time < res.end_time, Reservation.end_time > res.start_time),
        )
        .all()
    )
    for other in competing_requests:
        other.status = RequestStatus.REJECTED
        other.rejection_reason = "Room taken"
        other.decided_at = now_utc

    db.commit()
    return True, "Reservation request approved."