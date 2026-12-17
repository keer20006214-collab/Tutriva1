"""All booking, group-seat, payment and commission rules live here.

Key ideas (good to explain in your viva):
  * Every change happens inside a database TRANSACTION.
  * We lock the tutor's row with  SELECT ... FOR UPDATE  so two students can never
    take the same slot or the same last group seat at the same moment.
  * A booking stores its own copy (snapshot) of fee, date, time and duration, so
    history never changes when a tutor edits fees or availability later.
  * payments.booking_id and commission_records.booking_id are UNIQUE, so a duplicate
    payment or duplicate commission is impossible, even by mistake.
"""
from datetime import date, datetime, timedelta

from flask import current_app

from db import get_setting, transaction
from utils import fmt_time, make_reference, minutes_between, parse_time
from services.notifications import notify

# Bookings in these states "hold" a slot or a group seat.
ACTIVE = ("pending", "accepted", "confirmed", "completed")
ACTIVE_SQL = "('pending','accepted','confirmed','completed')"


class BookingError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.message, self.status = message, status


def _t(v):
    return fmt_time(v)


def _overlap_sql():
    # two time ranges overlap when each starts before the other ends
    return "b.start_time < %s AND b.end_time > %s"


# ------------------------------------------------------------------ slot state
def slot_state(cur, tutor, session_date, start, end, subject=None, mode=None, student_id=None):
    """Return {'individual': bool, 'group': {...}|None, 'reason': str|None} for one slot.
    `cur` is any cursor (inside or outside a transaction)."""
    cur.execute(f"""SELECT b.id, b.session_type, b.subject, b.mode, b.start_time, b.end_time,
                           b.group_session_id, b.student_id, b.status
                    FROM bookings b
                    WHERE b.tutor_id=%s AND b.session_date=%s AND b.status IN {ACTIVE_SQL}
                      AND {_overlap_sql()}""", (tutor["user_id"], session_date, end, start))
    rows = cur.fetchall()
    individual_free = not rows
    mine = any(student_id and r["student_id"] == student_id for r in rows)
    group = None
    if tutor["group_enabled"]:
        has_individual = any(r["session_type"] == "individual" for r in rows)
        other_group = [r for r in rows if r["session_type"] == "group" and
                       (_t(r["start_time"]) != start or _t(r["end_time"]) != end or
                        (subject and r["subject"].lower() != subject.lower()) or (mode and r["mode"] != mode))]
        if has_individual:
            group = {"available": False, "reason": "Slot booked for a one-on-one session"}
        elif other_group:
            group = {"available": False, "reason": "Another group is using this time"}
        else:
            same = [r for r in rows if r["session_type"] == "group"]
            held = len(same)
            cap = tutor["max_group_capacity"]
            fee = tutor["group_fee"]
            if same:
                cur.execute("SELECT capacity, fee_per_student FROM group_sessions WHERE id=%s",
                            (same[0]["group_session_id"],))
                gs = cur.fetchone()
                cap, fee = gs["capacity"], gs["fee_per_student"]
            group = {"available": held < cap, "participants": held, "capacity": cap,
                     "seats_left": max(0, cap - held), "fee": float(fee),
                     "reason": None if held < cap else "Group is full"}
    return {"individual": individual_free, "group": group, "mine": mine}


# ------------------------------------------------------------------ create
def create_booking(student_id, d):
    """d: tutor_id, subject, mode, session_type, session_date, start_time, end_time,
    location_note, student_note.  Raises BookingError."""
    tutor_id = d["tutor_id"]
    try:
        sdate = datetime.strptime(d["session_date"], "%Y-%m-%d").date()
        start, end = d["start_time"][:5], d["end_time"][:5]
        parse_time(start), parse_time(end)
    except (ValueError, KeyError, TypeError):
        raise BookingError("Please choose a valid date and time slot.")
    mode, stype = d.get("mode"), d.get("session_type")
    if mode not in ("online", "offline"):
        raise BookingError("Choose online or offline.")
    if stype not in ("individual", "group"):
        raise BookingError("Choose One-on-One or Small-Group.")
    now = datetime.now()
    if sdate < now.date() or sdate > now.date() + timedelta(days=90):
        raise BookingError("Choose a date within the next 90 days.")
    if sdate == now.date() and parse_time(start) <= now.time():
        raise BookingError("That time has already passed today.")

    with transaction() as cur:
        # Lock this tutor: bookings for the same tutor now run one after another.
        cur.execute("""SELECT t.*, u.is_active FROM tutors t JOIN users u ON u.id=t.user_id
                       WHERE t.user_id=%s FOR UPDATE""", (tutor_id,))
        tutor = cur.fetchone()
        if not tutor or not tutor["is_active"] or tutor["is_suspended"]:
            raise BookingError("This tutor is not available.", 404)
        if tutor["teaching_mode"] != "both" and tutor["teaching_mode"] != mode:
            raise BookingError(f"This tutor teaches {tutor['teaching_mode']} only.")
        cur.execute("SELECT subject_name FROM tutor_subjects WHERE tutor_id=%s AND LOWER(subject_name)=LOWER(%s)",
                    (tutor_id, d.get("subject", "")))
        subj = cur.fetchone()
        if not subj:
            raise BookingError("The tutor does not teach that subject.")
        subject = subj["subject_name"]
        if stype == "group" and not tutor["group_enabled"]:
            raise BookingError("This tutor has not enabled group teaching.")
        cur.execute("""SELECT id FROM tutor_availability WHERE tutor_id=%s AND day_of_week=%s
                       AND start_time=%s AND end_time=%s""", (tutor_id, sdate.weekday(), start, end))
        if not cur.fetchone():
            raise BookingError("That time slot is not offered by the tutor.")
        location_note = None
        if mode == "offline":
            cur.execute("SELECT area, label FROM tutor_locations WHERE tutor_id=%s", (tutor_id,))
            locs = cur.fetchall()
            wanted = (d.get("location_note") or "").strip()
            match = next((l for l in locs if l["area"] == wanted), None)
            if not match:
                raise BookingError("Choose one of the tutor's teaching areas for offline classes.")
            location_note = f"{match['area']}" + (f" - {match['label']}" if match["label"] else "")

        # Student cannot be in two classes at once
        cur.execute(f"""SELECT b.id FROM bookings b WHERE b.student_id=%s AND b.session_date=%s
                        AND b.status IN {ACTIVE_SQL} AND {_overlap_sql()}""",
                    (student_id, sdate, end, start))
        if cur.fetchone():
            raise BookingError("You already have a booking that overlaps with this time.", 409)

        state = slot_state(cur, tutor, sdate, start, end, subject, mode, student_id)
        duration = minutes_between(start, end)
        gs_id = None
        if stype == "individual":
            if not state["individual"]:
                raise BookingError("Sorry, this slot has just been taken. Please pick another.", 409)
            amount = tutor["individual_fee"]
        else:
            g = state["group"]
            if not g or not g["available"]:
                raise BookingError((g or {}).get("reason") or "Group booking is not available for this slot.", 409)
            cur.execute("""SELECT * FROM group_sessions WHERE tutor_id=%s AND session_date=%s
                           AND start_time=%s AND subject=%s AND mode=%s FOR UPDATE""",
                        (tutor_id, sdate, start, subject, mode))
            gs = cur.fetchone()
            if gs and gs["status"] != "open":
                raise BookingError("This group session is no longer open.", 409)
            if not gs:
                cur.execute("""INSERT INTO group_sessions (tutor_id, subject, mode, session_date, start_time,
                               end_time, capacity, fee_per_student) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
                            (tutor_id, subject, mode, sdate, start, end,
                             tutor["max_group_capacity"], tutor["group_fee"]))
                gs_id, amount = cur.lastrowid, tutor["group_fee"]
            else:
                gs_id = gs["id"]
                if g["participants"] == 0:        # nobody holds a seat: refresh to current tutor settings
                    cur.execute("UPDATE group_sessions SET capacity=%s, fee_per_student=%s WHERE id=%s",
                                (tutor["max_group_capacity"], tutor["group_fee"], gs_id))
                    amount = tutor["group_fee"]
                else:
                    amount = gs["fee_per_student"]
            # final seat check inside the lock
            cur.execute(f"SELECT COUNT(*) c FROM bookings WHERE group_session_id=%s AND status IN {ACTIVE_SQL}", (gs_id,))
            held = cur.fetchone()["c"]
            cur.execute("SELECT capacity FROM group_sessions WHERE id=%s", (gs_id,))
            if held >= cur.fetchone()["capacity"]:
                raise BookingError("Sorry, the last seat was just taken.", 409)

        cur.execute("""INSERT INTO bookings (student_id, tutor_id, subject, mode, session_type, group_session_id,
                       session_date, start_time, end_time, duration_minutes, amount, location_note, student_note)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                    (student_id, tutor_id, subject, mode, stype, gs_id, sdate, start, end, duration, amount,
                     location_note, (d.get("student_note") or "")[:400]))
        booking_id = cur.lastrowid
        if gs_id:
            cur.execute("INSERT INTO group_participants (group_session_id, booking_id, student_id) VALUES (%s,%s,%s)",
                        (gs_id, booking_id, student_id))
        notify(cur, tutor_id, "New booking request", f"A student requested {subject} on {sdate}.", "/tutor/dashboard")
        return booking_id


# ------------------------------------------------------------------ helpers
def _lock_booking(cur, booking_id):
    cur.execute("SELECT * FROM bookings WHERE id=%s FOR UPDATE", (booking_id,))
    b = cur.fetchone()
    if not b:
        raise BookingError("Booking not found.", 404)
    return b


def _sync_participant(cur, booking_id, status):
    mapping = {"pending": "requested", "accepted": "approved", "confirmed": "approved",
               "rejected": "rejected", "cancelled": "cancelled", "completed": "attended"}
    cur.execute("UPDATE group_participants SET status=%s WHERE booking_id=%s", (mapping[status], booking_id))


def _commission(cur, booking):
    """Record commission ONCE for a completed booking with a paid payment."""
    cur.execute("SELECT * FROM payments WHERE booking_id=%s FOR UPDATE", (booking["id"],))
    pay = cur.fetchone()
    if not pay or pay["status"] != "paid":
        return False
    cur.execute("SELECT id FROM commission_records WHERE booking_id=%s", (booking["id"],))
    if cur.fetchone():
        return False                                   # already recorded
    cur.execute("SELECT value FROM settings WHERE name='commission_percent'")
    row = cur.fetchone()
    pct = float(row["value"]) if row else 10.0
    gross = float(booking["amount"])
    comm = round(gross * pct / 100, 2)
    cur.execute("""INSERT INTO commission_records (booking_id, payment_id, tutor_id, gross_amount,
                   commission_percent, commission_amount, net_amount) VALUES (%s,%s,%s,%s,%s,%s,%s)""",
                (booking["id"], pay["id"], booking["tutor_id"], gross, pct, comm, round(gross - comm, 2)))
    return True


# ------------------------------------------------------------------ tutor actions
def tutor_respond(tutor_id, booking_id, action):
    if action not in ("accept", "reject"):
        raise BookingError("Invalid action.")
    with transaction() as cur:
        b = _lock_booking(cur, booking_id)
        if b["tutor_id"] != tutor_id:
            raise BookingError("Booking not found.", 404)
        if b["status"] != "pending":
            raise BookingError(f"This request is already {b['status']}.", 409)
        new = "accepted" if action == "accept" else "rejected"
        cur.execute("UPDATE bookings SET status=%s, responded_at=NOW() WHERE id=%s", (new, booking_id))
        _sync_participant(cur, booking_id, new)
        notify(cur, b["student_id"], f"Booking {new}", f"Your {b['subject']} booking request was {new}.", "/student/dashboard")
        return new


def tutor_cash_received(tutor_id, booking_id):
    with transaction() as cur:
        b = _lock_booking(cur, booking_id)
        if b["tutor_id"] != tutor_id:
            raise BookingError("Booking not found.", 404)
        cur.execute("SELECT * FROM payments WHERE booking_id=%s FOR UPDATE", (booking_id,))
        p = cur.fetchone()
        if not p or p["method"] != "cash" or p["status"] != "pending":
            raise BookingError("No pending cash payment for this booking.", 409)
        if b["status"] != "accepted":
            raise BookingError("Booking is not awaiting payment.", 409)
        cur.execute("UPDATE payments SET status='paid', paid_at=NOW() WHERE id=%s", (p["id"],))
        cur.execute("UPDATE bookings SET status='confirmed', confirmed_at=NOW() WHERE id=%s", (booking_id,))
        _sync_participant(cur, booking_id, "confirmed")
        notify(cur, b["student_id"], "Cash payment confirmed", f"Your tutor confirmed cash payment for booking #{booking_id}.", "/student/dashboard")


def _check_can_complete(b):
    if not current_app.config["ALLOW_EARLY_COMPLETION"]:
        start = datetime.combine(b["session_date"], (datetime.min + b["start_time"]).time())
        if start > datetime.now():
            raise BookingError("You can mark a class completed only after it has started.", 409)


def complete_booking(tutor_id, booking_id):
    with transaction() as cur:
        b = _lock_booking(cur, booking_id)
        if b["tutor_id"] != tutor_id:
            raise BookingError("Booking not found.", 404)
        if b["session_type"] == "group":
            raise BookingError("Complete group classes from the Group Sessions list.", 409)
        if b["status"] != "confirmed":
            raise BookingError("Only confirmed (paid) classes can be marked completed.", 409)
        _check_can_complete(b)
        cur.execute("UPDATE bookings SET status='completed', completed_at=NOW() WHERE id=%s", (booking_id,))
        _commission(cur, b)
        notify(cur, b["student_id"], "Class completed", f"Your {b['subject']} class is marked completed. You can now leave a review.", "/student/dashboard")


def complete_group(tutor_id, group_id):
    with transaction() as cur:
        cur.execute("SELECT * FROM group_sessions WHERE id=%s FOR UPDATE", (group_id,))
        gs = cur.fetchone()
        if not gs or gs["tutor_id"] != tutor_id:
            raise BookingError("Group session not found.", 404)
        if gs["status"] != "open":
            raise BookingError("This group session is already closed.", 409)
        cur.execute("SELECT * FROM bookings WHERE group_session_id=%s FOR UPDATE", (group_id,))
        rows = cur.fetchall()
        confirmed = [r for r in rows if r["status"] == "confirmed"]
        if not confirmed:
            raise BookingError("No confirmed (paid) participants yet.", 409)
        _check_can_complete(confirmed[0])
        for r in confirmed:
            cur.execute("UPDATE bookings SET status='completed', completed_at=NOW() WHERE id=%s", (r["id"],))
            _sync_participant(cur, r["id"], "completed")
            _commission(cur, r)
        # students who never paid/confirmed are released
        for r in rows:
            if r["status"] in ("pending", "accepted"):
                cur.execute("""UPDATE bookings SET status='cancelled', cancelled_by='tutor', cancelled_at=NOW()
                               WHERE id=%s""", (r["id"],))
                _sync_participant(cur, r["id"], "cancelled")
        cur.execute("UPDATE group_sessions SET status='completed' WHERE id=%s", (group_id,))
        for r in confirmed:
            notify(cur, r["student_id"], "Group class completed", f"Your {r['subject']} group class is marked completed. You can now leave a review.", "/student/dashboard")
        return len(confirmed)


# ------------------------------------------------------------------ student actions
def record_payment(student_id, booking_id, method):
    if method not in ("demo_upi", "demo_online", "cash"):
        raise BookingError("Choose a payment method.")
    with transaction() as cur:
        b = _lock_booking(cur, booking_id)
        if b["student_id"] != student_id:
            raise BookingError("Booking not found.", 404)
        if b["status"] != "accepted":
            raise BookingError("You can pay only after the tutor accepts the booking.", 409)
        cur.execute("SELECT * FROM payments WHERE booking_id=%s FOR UPDATE", (booking_id,))
        p = cur.fetchone()
        paid = method != "cash"
        ref = make_reference("DEMO" if paid else "CASH")
        if p and p["status"] == "paid":
            raise BookingError("This booking is already paid.", 409)
        if p:
            cur.execute("""UPDATE payments SET method=%s, status=%s, reference=%s, paid_at=%s WHERE id=%s""",
                        (method, "paid" if paid else "pending", ref, datetime.now() if paid else None, p["id"]))
        else:
            cur.execute("""INSERT INTO payments (booking_id, student_id, tutor_id, amount, method, status, reference, paid_at)
                           VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
                        (booking_id, student_id, b["tutor_id"], b["amount"], method,
                         "paid" if paid else "pending", ref, datetime.now() if paid else None))
        if paid:
            cur.execute("UPDATE bookings SET status='confirmed', confirmed_at=NOW() WHERE id=%s", (booking_id,))
            _sync_participant(cur, booking_id, "confirmed")
        notify(cur, b["tutor_id"], "Payment update", f"Payment status for booking #{booking_id}: {'paid' if paid else 'cash pending'}.", "/tutor/dashboard")
        return {"status": "paid" if paid else "pending", "reference": ref}


def cancel_booking(actor, booking_id, reason=None):
    """actor = {'role': 'student'|'tutor'|'admin', 'id': user id}"""
    with transaction() as cur:
        b = _lock_booking(cur, booking_id)
        role = actor["role"]
        if (role == "student" and b["student_id"] != actor["id"]) or \
           (role == "tutor" and b["tutor_id"] != actor["id"]):
            raise BookingError("Booking not found.", 404)
        if b["status"] not in ("pending", "accepted", "confirmed"):
            raise BookingError(f"A {b['status']} booking cannot be cancelled.", 409)
        reason = (reason or "No reason provided").strip()[:300]
        cur.execute("""UPDATE bookings SET status='cancelled', cancelled_by=%s, cancelled_at=NOW(),
                       cancellation_reason=%s WHERE id=%s""", (role, reason, booking_id))
        _sync_participant(cur, booking_id, "cancelled")
        # paid demo payment is marked refunded; no commission is ever created for it
        cur.execute("UPDATE payments SET status='refunded' WHERE booking_id=%s AND status='paid'", (booking_id,))
        cur.execute("DELETE FROM payments WHERE booking_id=%s AND status='pending'", (booking_id,))
        if role == "student":
            notify(cur, b["tutor_id"], "Booking cancelled", f"A student cancelled booking #{booking_id}. Reason: {reason}", "/tutor/dashboard")
        elif role == "tutor":
            notify(cur, b["student_id"], "Booking cancelled", f"Your tutor cancelled booking #{booking_id}. Reason: {reason}", "/student/dashboard")
        else:
            notify(cur, b["student_id"], "Booking cancelled by admin", f"Booking #{booking_id} was cancelled. Reason: {reason}", "/student/dashboard")
            notify(cur, b["tutor_id"], "Booking cancelled by admin", f"Booking #{booking_id} was cancelled. Reason: {reason}", "/tutor/dashboard")
