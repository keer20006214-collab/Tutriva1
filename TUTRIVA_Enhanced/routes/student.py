"""Student dashboard, profile, bookings, payments, reviews. Every query is filtered by the
logged-in student's id, so one student can never see another student's records."""
from flask import Blueprint, render_template, request

from db import execute, query
from services.booking_service import BookingError, cancel_booking, create_booking, record_payment
from utils import (clean_text, fail, log_activity, login_required, ok, to_int)

bp = Blueprint("student", __name__)


@bp.get("/student/dashboard")
@login_required("student")
def dashboard_page():
    return render_template("student/dashboard.html")


def _stats(sid):
    s = query("""SELECT COUNT(*) total,
        SUM(status='completed') completed,
        SUM(status IN ('accepted','confirmed') AND session_date >= CURDATE()) upcoming,
        SUM(status='pending') pending,
        SUM(status='cancelled') cancelled,
        SUM(status='rejected') rejected,
        MIN(CASE WHEN status='completed' THEN session_date END) first_completed,
        MAX(CASE WHEN status='completed' THEN session_date END) last_completed
        FROM bookings WHERE student_id=%s""", (sid,), one=True)
    s = {k: (v if v is not None else 0) if k not in ("first_completed", "last_completed") else v
         for k, v in s.items()}
    s["spent"] = float(query("""SELECT COALESCE(SUM(p.amount),0) x FROM payments p JOIN bookings b ON b.id=p.booking_id
                                WHERE b.student_id=%s AND b.status='completed' AND p.status='paid'""",
                             (sid,), one=True)["x"])
    last = query("""SELECT u.full_name, b.tutor_id, b.created_at FROM bookings b JOIN users u ON u.id=b.tutor_id
                    WHERE b.student_id=%s ORDER BY b.created_at DESC, b.id DESC LIMIT 1""", (sid,), one=True)
    s["latest_booked_tutor"] = last
    return s


BOOKING_SELECT = """SELECT b.id, b.tutor_id, tu.full_name AS tutor_name, t.photo AS tutor_photo,
        t.highest_qualification AS tutor_qualification, t.total_experience_years AS tutor_experience,
        b.subject, b.created_at AS booked_on, b.session_date, b.start_time, b.end_time, b.duration_minutes,
        b.mode, b.session_type, b.status, b.amount, b.location_note, b.completed_at, b.cancelled_by, b.cancellation_reason,
        COALESCE(p.status,'unpaid') AS payment_status, p.method AS payment_method, p.reference AS payment_reference,
        CASE WHEN p.status='paid' THEN p.amount ELSE 0 END AS amount_paid,
        b.group_session_id,
        (SELECT COUNT(*) FROM bookings gb WHERE gb.group_session_id=b.group_session_id
            AND gb.status IN ('pending','accepted','confirmed','completed')) AS group_participants,
        (SELECT capacity FROM group_sessions g WHERE g.id=b.group_session_id) AS group_capacity,
        (SELECT rating FROM reviews r WHERE r.booking_id=b.id) AS my_rating
    FROM bookings b
    JOIN users tu ON tu.id=b.tutor_id
    JOIN tutors t ON t.user_id=b.tutor_id
    LEFT JOIN payments p ON p.booking_id=b.id"""


@bp.get("/api/student/dashboard")
@login_required("student")
def dashboard():
    sid = request.user["id"]
    recent = query(BOOKING_SELECT + " WHERE b.student_id=%s ORDER BY b.created_at DESC, b.id DESC LIMIT 5", (sid,))
    upcoming = query(BOOKING_SELECT + """ WHERE b.student_id=%s AND b.status IN ('accepted','confirmed')
                     AND b.session_date >= CURDATE() ORDER BY b.session_date, b.start_time LIMIT 10""", (sid,))
    return ok(name=request.user["full_name"], stats=_stats(sid), recent=recent, upcoming=upcoming)


@bp.get("/api/student/bookings")
@login_required("student")
def bookings():
    a = request.args
    where, args = ["b.student_id=%s"], [request.user["id"]]
    if a.get("date_from"):
        where.append("b.session_date >= %s"); args.append(a["date_from"])
    if a.get("date_to"):
        where.append("b.session_date <= %s"); args.append(a["date_to"])
    if a.get("subject"):
        where.append("b.subject = %s"); args.append(a["subject"])
    if to_int(a.get("tutor_id")):
        where.append("b.tutor_id = %s"); args.append(to_int(a["tutor_id"]))
    status = a.get("status")
    if status == "upcoming":
        where.append("b.status IN ('accepted','confirmed') AND b.session_date >= CURDATE()")
    elif status in ("pending", "accepted", "rejected", "confirmed", "completed", "cancelled"):
        where.append("b.status = %s"); args.append(status)
    rows = query(BOOKING_SELECT + " WHERE " + " AND ".join(where) +
                 " ORDER BY b.session_date DESC, b.start_time DESC, b.id DESC", args)
    return ok(bookings=rows)


@bp.get("/api/student/tutors")
@login_required("student")
def my_tutors():
    """Complete list of tutors the student has booked (for filters and Book Again)."""
    rows = query("""SELECT b.tutor_id, u.full_name, t.photo, t.highest_qualification,
            COUNT(*) AS total_bookings, SUM(b.status='completed') AS completed_classes,
            MAX(b.created_at) AS last_booked_on,
            MAX(CASE WHEN b.status='completed' THEN b.session_date END) AS last_class_date,
            (SELECT b2.subject FROM bookings b2 WHERE b2.student_id=b.student_id AND b2.tutor_id=b.tutor_id
               ORDER BY b2.created_at DESC, b2.id DESC LIMIT 1) AS last_subject
        FROM bookings b JOIN users u ON u.id=b.tutor_id JOIN tutors t ON t.user_id=b.tutor_id
        WHERE b.student_id=%s GROUP BY b.tutor_id, u.full_name, t.photo, t.highest_qualification, b.student_id
        ORDER BY last_booked_on DESC""", (request.user["id"],))
    subjects = query("SELECT DISTINCT subject FROM bookings WHERE student_id=%s ORDER BY subject", (request.user["id"],))
    return ok(tutors=rows, subjects=[s["subject"] for s in subjects])


@bp.get("/api/student/profile")
@login_required("student")
def get_profile():
    u = request.user
    p = query("SELECT grade_level, school, city, about FROM students WHERE user_id=%s", (u["id"],), one=True)
    joined = query("SELECT created_at FROM users WHERE id=%s", (u["id"],), one=True)["created_at"]
    return ok(profile={**p, "full_name": u["full_name"], "email": u["email"], "mobile": u["mobile"],
                       "member_since": joined}, stats=_stats(u["id"]))


@bp.put("/api/student/profile")
@login_required("student")
def update_profile():
    d = request.get_json(silent=True) or {}
    name = clean_text(d.get("full_name"), 120)
    if len(name) < 2:
        return fail("Please enter your name.")
    execute("UPDATE users SET full_name=%s WHERE id=%s", (name, request.user["id"]))
    execute("UPDATE students SET grade_level=%s, school=%s, city=%s, about=%s WHERE user_id=%s",
            (clean_text(d.get("grade_level"), 60), clean_text(d.get("school"), 120),
             clean_text(d.get("city"), 80), clean_text(d.get("about"), 500), request.user["id"]))
    return ok(message="Profile updated.")


# ---------- booking actions ----------
@bp.post("/api/bookings")
@login_required("student")
def book():
    d = request.get_json(silent=True) or {}
    d["tutor_id"] = to_int(d.get("tutor_id"))
    if not d["tutor_id"]:
        return fail("Choose a tutor.")
    try:
        bid = create_booking(request.user["id"], d)
    except BookingError as e:
        return fail(e.message, e.status)
    log_activity(request.user["id"], "booking_requested", f"booking #{bid}")
    return ok(booking_id=bid, message="Booking request sent! The tutor will accept or reject it soon.")


@bp.post("/api/bookings/<int:bid>/pay")
@login_required("student")
def pay(bid):
    d = request.get_json(silent=True) or {}
    try:
        res = record_payment(request.user["id"], bid, d.get("method"))
    except BookingError as e:
        return fail(e.message, e.status)
    log_activity(request.user["id"], "payment_recorded", f"booking #{bid} {d.get('method')}")
    msg = ("Demo payment recorded (no real money moved). Your booking is confirmed!" if res["status"] == "paid"
           else "Cash payment noted. Pay the tutor in person; your booking is confirmed once they mark it received.")
    return ok(message=msg, **res)


@bp.post("/api/student/bookings/<int:bid>/cancel")
@login_required("student")
def cancel(bid):
    d = request.get_json(silent=True) or {}
    try:
        cancel_booking({"role": "student", "id": request.user["id"]}, bid, clean_text(d.get("reason"), 300))
    except BookingError as e:
        return fail(e.message, e.status)
    log_activity(request.user["id"], "booking_cancelled", f"booking #{bid} by student")
    return ok(message="Booking cancelled.")


@bp.get("/api/student/favorites")
@login_required("student")
def favorites():
    rows = query("""SELECT t.user_id AS tutor_id, u.full_name, t.photo, t.city, t.highest_qualification,
                   t.specialization, t.total_experience_years, t.individual_fee, t.teaching_mode
                   FROM tutor_favorites f JOIN tutors t ON t.user_id=f.tutor_id
                   JOIN users u ON u.id=t.user_id WHERE f.student_id=%s AND u.is_active=1
                   ORDER BY f.created_at DESC""", (request.user["id"],))
    return ok(favorites=rows)


@bp.post("/api/student/favorites/<int:tutor_id>")
@login_required("student")
def add_favorite(tutor_id):
    if not query("SELECT user_id FROM tutors WHERE user_id=%s", (tutor_id,), one=True):
        return fail("Tutor not found.", 404)
    execute("INSERT IGNORE INTO tutor_favorites (student_id,tutor_id) VALUES (%s,%s)",
            (request.user["id"], tutor_id))
    return ok(message="Tutor saved to favourites.")


@bp.delete("/api/student/favorites/<int:tutor_id>")
@login_required("student")
def remove_favorite(tutor_id):
    execute("DELETE FROM tutor_favorites WHERE student_id=%s AND tutor_id=%s",
            (request.user["id"], tutor_id))
    return ok(message="Tutor removed from favourites.")


@bp.post("/api/bookings/<int:bid>/review")
@login_required("student")
def review(bid):
    d = request.get_json(silent=True) or {}
    rating = to_int(d.get("rating"))
    if rating is None or not 1 <= rating <= 5:
        return fail("Choose a rating from 1 to 5.")
    b = query("SELECT tutor_id, status FROM bookings WHERE id=%s AND student_id=%s",
              (bid, request.user["id"]), one=True)
    if not b:
        return fail("Booking not found.", 404)
    if b["status"] != "completed":
        return fail("You can review a class after it is completed.", 409)
    if query("SELECT id FROM reviews WHERE booking_id=%s", (bid,), one=True):
        return fail("You already reviewed this class.", 409)
    execute("INSERT INTO reviews (booking_id, student_id, tutor_id, rating, comment) VALUES (%s,%s,%s,%s,%s)",
            (bid, request.user["id"], b["tutor_id"], rating, clean_text(d.get("comment"), 500)))
    return ok(message="Thanks for your review!")
