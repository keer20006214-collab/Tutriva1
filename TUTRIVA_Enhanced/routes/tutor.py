"""Tutor dashboard, requests, teaching history, earnings, profile and featured listing.
Every query is filtered by the logged-in tutor's id."""
from datetime import datetime, timedelta

from flask import Blueprint, render_template, request

from db import execute, query, transaction
from services.booking_service import (BookingError, cancel_booking, complete_booking, complete_group,
                                      tutor_cash_received, tutor_respond)
from services.tutor_profile import ProfileError, parse_profile, save_photo, write_profile
from utils import clean_text, fail, log_activity, login_required, make_reference, ok, to_int

bp = Blueprint("tutor", __name__)


@bp.get("/tutor/dashboard")
@login_required("tutor")
def dashboard_page():
    return render_template("tutor/dashboard.html")


def _earn(tid):
    r = query("""SELECT COUNT(*) sessions,
            COALESCE(SUM(c.gross_amount),0) gross,
            COALESCE(SUM(c.commission_amount),0) commission,
            COALESCE(SUM(c.net_amount),0) net,
            COALESCE(SUM(CASE WHEN b.session_type='individual' THEN c.gross_amount END),0) individual_gross,
            COALESCE(SUM(CASE WHEN b.session_type='group' THEN c.gross_amount END),0) group_gross,
            COALESCE(SUM(CASE WHEN b.session_type='individual' THEN c.net_amount END),0) individual_net,
            COALESCE(SUM(CASE WHEN b.session_type='group' THEN c.net_amount END),0) group_net
        FROM commission_records c JOIN bookings b ON b.id=c.booking_id WHERE c.tutor_id=%s""", (tid,), one=True)
    return {k: (float(v) if k != "sessions" else v) for k, v in r.items()}


HIST_SELECT = """SELECT b.id AS session_id, b.student_id, su.full_name AS student_name,
        st.grade_level AS student_grade, st.school AS student_school, st.city AS student_city,
        b.subject, b.created_at AS booked_on, b.session_date, b.start_time, b.end_time, b.duration_minutes,
        b.mode, b.session_type, b.status, b.completed_at, b.location_note, b.student_note, b.amount, b.cancelled_by, b.cancellation_reason,
        COALESCE(p.status,'unpaid') AS payment_status, p.method AS payment_method,
        c.commission_amount, c.net_amount, c.commission_percent,
        b.group_session_id,
        (SELECT COUNT(*) FROM bookings gb WHERE gb.group_session_id=b.group_session_id
            AND gb.status IN ('pending','accepted','confirmed','completed')) AS group_participants,
        (SELECT capacity FROM group_sessions g WHERE g.id=b.group_session_id) AS group_capacity
    FROM bookings b
    JOIN users su ON su.id=b.student_id
    JOIN students st ON st.user_id=b.student_id
    LEFT JOIN payments p ON p.booking_id=b.id
    LEFT JOIN commission_records c ON c.booking_id=b.id"""


@bp.get("/api/tutor/dashboard")
@login_required("tutor")
def dashboard():
    tid = request.user["id"]
    s = query("""SELECT SUM(status='completed') completed,
            SUM(status IN ('accepted','confirmed') AND session_date >= CURDATE()) upcoming,
            SUM(status='pending') pending, SUM(status='cancelled') cancelled,
            COUNT(DISTINCT CASE WHEN status='completed' THEN student_id END) students_taught,
            MIN(CASE WHEN status='completed' THEN session_date END) first_completed,
            MAX(CASE WHEN status='completed' THEN session_date END) last_completed
        FROM bookings WHERE tutor_id=%s""", (tid,), one=True)
    stats = {k: (v if v is not None else 0) if "completed" not in k or k == "completed" else v
             for k, v in s.items()}
    e = _earn(tid)
    upcoming = query(HIST_SELECT + """ WHERE b.tutor_id=%s AND b.status IN ('accepted','confirmed')
                     AND b.session_date >= CURDATE() ORDER BY b.session_date, b.start_time LIMIT 10""", (tid,))
    recent = query(HIST_SELECT + " WHERE b.tutor_id=%s ORDER BY b.created_at DESC, b.id DESC LIMIT 6", (tid,))
    monthly = query("""SELECT DATE_FORMAT(b.session_date,'%%Y-%%m') month, SUM(c.net_amount) net,
                       SUM(c.gross_amount) gross, COUNT(*) sessions
                       FROM commission_records c JOIN bookings b ON b.id=c.booking_id
                       WHERE c.tutor_id=%s GROUP BY month ORDER BY month""", (tid,))
    return ok(name=request.user["full_name"], stats=stats, earnings=e, upcoming=upcoming, recent=recent,
              monthly=monthly, is_featured=_featured_status(tid) is not None)


@bp.get("/api/tutor/requests")
@login_required("tutor")
def requests_list():
    tid = request.user["id"]
    pending = query(HIST_SELECT + " WHERE b.tutor_id=%s AND b.status='pending' ORDER BY b.session_date, b.start_time", (tid,))
    awaiting = query(HIST_SELECT + """ WHERE b.tutor_id=%s AND b.status='accepted'
                     ORDER BY b.session_date, b.start_time""", (tid,))
    return ok(pending=pending, awaiting_payment=awaiting)


@bp.post("/api/tutor/bookings/<int:bid>/<action>")
@login_required("tutor")
def booking_action(bid, action):
    tid = request.user["id"]
    try:
        if action in ("accept", "reject"):
            new = tutor_respond(tid, bid, action)
            msg = f"Request {new}."
        elif action == "cash-received":
            tutor_cash_received(tid, bid)
            msg = "Cash payment recorded. Booking confirmed."
        elif action == "complete":
            complete_booking(tid, bid)
            msg = "Class marked completed. Earnings and commission recorded."
        elif action == "cancel":
            d = request.get_json(silent=True) or {}
            cancel_booking({"role": "tutor", "id": tid}, bid, clean_text(d.get("reason"), 300))
            msg = "Booking cancelled."
        else:
            return fail("Unknown action.", 404)
    except BookingError as e:
        return fail(e.message, e.status)
    log_activity(tid, f"booking_{action}", f"booking #{bid}")
    return ok(message=msg)


@bp.get("/api/tutor/group-sessions")
@login_required("tutor")
def group_sessions():
    tid = request.user["id"]
    groups = query("""SELECT g.*, (SELECT COUNT(*) FROM bookings b WHERE b.group_session_id=g.id
                        AND b.status IN ('pending','accepted','confirmed','completed')) AS participants
                      FROM group_sessions g WHERE g.tutor_id=%s ORDER BY g.session_date DESC, g.start_time DESC""", (tid,))
    for g in groups:
        g["seats_left"] = max(0, g["capacity"] - g["participants"])
        g["members"] = query("""SELECT b.id AS booking_id, u.full_name, b.status, COALESCE(p.status,'unpaid') payment_status,
                                       b.amount FROM bookings b JOIN users u ON u.id=b.student_id
                                LEFT JOIN payments p ON p.booking_id=b.id
                                WHERE b.group_session_id=%s ORDER BY b.created_at""", (g["id"],))
    return ok(groups=groups)


@bp.post("/api/tutor/group-sessions/<int:gid>/complete")
@login_required("tutor")
def group_complete(gid):
    try:
        n = complete_group(request.user["id"], gid)
    except BookingError as e:
        return fail(e.message, e.status)
    log_activity(request.user["id"], "group_completed", f"group #{gid}, {n} students")
    return ok(message=f"Group class completed for {n} student(s). Commission recorded for each paid student.")


@bp.get("/api/tutor/history")
@login_required("tutor")
def history():
    a = request.args
    where, args = ["b.tutor_id=%s"], [request.user["id"]]
    if a.get("date_from"):
        where.append("b.session_date >= %s"); args.append(a["date_from"])
    if a.get("date_to"):
        where.append("b.session_date <= %s"); args.append(a["date_to"])
    if a.get("student"):
        where.append("su.full_name LIKE %s"); args.append(f"%{a['student'].strip()}%")
    if a.get("subject"):
        where.append("b.subject = %s"); args.append(a["subject"])
    if a.get("session_type") in ("individual", "group"):
        where.append("b.session_type = %s"); args.append(a["session_type"])
    if a.get("status") in ("pending", "accepted", "rejected", "confirmed", "completed", "cancelled"):
        where.append("b.status = %s"); args.append(a["status"])
    if a.get("payment_status") == "unpaid":
        where.append("p.id IS NULL")
    elif a.get("payment_status") in ("pending", "paid", "refunded"):
        where.append("p.status = %s"); args.append(a["payment_status"])
    rows = query(HIST_SELECT + " WHERE " + " AND ".join(where) +
                 " ORDER BY b.session_date DESC, b.start_time DESC, b.id DESC", args)
    subjects = query("SELECT DISTINCT subject FROM bookings WHERE tutor_id=%s ORDER BY subject", (request.user["id"],))
    students = query("""SELECT b.student_id, u.full_name, COUNT(*) AS completed_classes,
                               MIN(b.session_date) first_class, MAX(b.session_date) last_class
                        FROM bookings b JOIN users u ON u.id=b.student_id
                        WHERE b.tutor_id=%s AND b.status='completed' GROUP BY b.student_id, u.full_name
                        ORDER BY last_class DESC""", (request.user["id"],))
    return ok(history=rows, subjects=[s["subject"] for s in subjects], students_taught=students)


@bp.get("/api/tutor/earnings")
@login_required("tutor")
def earnings():
    tid = request.user["id"]
    rows = query("""SELECT b.id AS session_id, b.session_date, b.start_time, b.end_time, b.subject, b.session_type,
            b.mode, su.full_name AS student_name, b.group_session_id,
            c.gross_amount, c.commission_percent, c.commission_amount, c.net_amount, p.status AS payment_status,
            p.method AS payment_method, b.completed_at
        FROM commission_records c JOIN bookings b ON b.id=c.booking_id JOIN users su ON su.id=b.student_id
        JOIN payments p ON p.id=c.payment_id WHERE c.tutor_id=%s
        ORDER BY b.session_date DESC, b.start_time DESC, b.id DESC""", (tid,))
    monthly = query("""SELECT DATE_FORMAT(b.session_date,'%%Y-%%m') month, SUM(c.net_amount) net,
                       SUM(c.gross_amount) gross, COUNT(*) sessions
                       FROM commission_records c JOIN bookings b ON b.id=c.booking_id
                       WHERE c.tutor_id=%s GROUP BY month ORDER BY month""", (tid,))
    return ok(earnings=rows, totals=_earn(tid), monthly=monthly)


# ---------------- profile ----------------
@bp.get("/api/tutor/profile")
@login_required("tutor")
def get_profile():
    tid = request.user["id"]
    t = query("SELECT * FROM tutors WHERE user_id=%s", (tid,), one=True)
    t.update(full_name=request.user["full_name"], email=request.user["email"], mobile=request.user["mobile"])
    t["subjects"] = query("SELECT subject_name, level, experience_years, description FROM tutor_subjects WHERE tutor_id=%s", (tid,))
    t["locations"] = query("SELECT city, area, label, latitude, longitude, travel_radius_km FROM tutor_locations WHERE tutor_id=%s", (tid,))
    t["availability"] = query("SELECT day_of_week, start_time, end_time FROM tutor_availability WHERE tutor_id=%s ORDER BY day_of_week, start_time", (tid,))
    return ok(profile=t)


@bp.post("/api/tutor/profile")
@login_required("tutor")
def update_profile():
    """Profile edits only change CURRENT settings. Old bookings keep their own fee/subject/time."""
    tid = request.user["id"]
    name = clean_text(request.form.get("full_name"), 120)
    if len(name) < 2:
        return fail("Please enter your name.")
    try:
        profile = parse_profile(request.form)
        photo = save_photo(request.files.get("photo"))
    except ProfileError as e:
        return fail(str(e))
    with transaction() as cur:
        cur.execute("UPDATE users SET full_name=%s WHERE id=%s", (name, tid))
        write_profile(cur, tid, profile, photo)
    log_activity(tid, "profile_updated")
    return ok(message="Profile updated. Existing bookings keep their original fee and details.")


# ---------------- featured listing ----------------
def _featured_status(tid):
    return query("""SELECT id, days, amount, start_at, end_at FROM featured_listings
                    WHERE tutor_id=%s AND status='active' AND start_at<=NOW() AND end_at>NOW()
                    ORDER BY end_at DESC LIMIT 1""", (tid,), one=True)


@bp.get("/api/tutor/featured")
@login_required("tutor")
def featured_info():
    tid = request.user["id"]
    return ok(current=_featured_status(tid),
              packages=query("SELECT id, days, price FROM featured_packages WHERE is_active=1 ORDER BY days"),
              history=query("""SELECT id, days, amount, payment_method, reference, status, start_at, end_at
                               FROM featured_listings WHERE tutor_id=%s ORDER BY created_at DESC""", (tid,)))


@bp.post("/api/tutor/featured")
@login_required("tutor")
def featured_buy():
    tid = request.user["id"]
    d = request.get_json(silent=True) or {}
    method = d.get("method")
    if method not in ("demo_upi", "demo_online"):
        return fail("Choose a demo payment method.")
    pkg = query("SELECT * FROM featured_packages WHERE id=%s AND is_active=1", (to_int(d.get("package_id")),), one=True)
    if not pkg:
        return fail("Package not available.", 404)
    with transaction() as cur:
        cur.execute("SELECT user_id FROM tutors WHERE user_id=%s FOR UPDATE", (tid,))
        cur.execute("SELECT MAX(end_at) e FROM featured_listings WHERE tutor_id=%s AND status='active'", (tid,))
        latest = cur.fetchone()["e"]
        start = max(datetime.now(), latest) if latest else datetime.now()   # extends if already featured
        cur.execute("""INSERT INTO featured_listings (tutor_id, package_id, days, amount, payment_method, reference,
                       start_at, end_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
                    (tid, pkg["id"], pkg["days"], pkg["price"], method, make_reference("FEAT"),
                     start, start + timedelta(days=pkg["days"])))
    log_activity(tid, "featured_purchased", f"{pkg['days']} days")
    return ok(message=f"You are featured for {pkg['days']} days (demo payment, no real money moved).")
