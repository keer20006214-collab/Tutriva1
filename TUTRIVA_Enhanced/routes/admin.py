
"""Admin dashboard and management. Every route requires role = admin."""
from datetime import datetime, timedelta

from flask import Blueprint, render_template, request

from db import execute, get_setting, query
from services.booking_service import BookingError, cancel_booking
from utils import clean_text, fail, log_activity, login_required, ok, to_float, to_int

bp = Blueprint("admin", __name__)


@bp.get("/admin/dashboard")
@login_required("admin")
def dashboard_page():
    return render_template("admin/dashboard.html")


@bp.get("/api/admin/overview")
@login_required("admin")
def overview():
    c = query("""SELECT (SELECT COUNT(*) FROM users WHERE role='student') students,
        (SELECT COUNT(*) FROM users WHERE role='tutor') tutors,
        (SELECT COUNT(*) FROM bookings) bookings,
        (SELECT COUNT(*) FROM bookings WHERE status='completed') completed,
        (SELECT COUNT(*) FROM bookings WHERE status='pending') pending,
        (SELECT COUNT(*) FROM bookings WHERE status='cancelled') cancelled,
        (SELECT COALESCE(SUM(commission_amount),0) FROM commission_records) commission_revenue,
        (SELECT COALESCE(SUM(amount),0) FROM featured_listings WHERE status='active') featured_revenue,
        (SELECT COUNT(*) FROM payments) payments,
        (SELECT COALESCE(SUM(amount),0) FROM payments WHERE status='paid') payments_total,
        (SELECT COUNT(*) FROM featured_listings WHERE status='active' AND end_at>NOW() AND start_at<=NOW()) active_featured""",
              one=True)

    c = {k: float(v) for k, v in c.items()}
    c["total_revenue"] = round(
        c["commission_revenue"] + c["featured_revenue"], 2
    )
    c["commission_percent"] = float(
        get_setting("commission_percent", "10")
    )

    monthly = query("""SELECT DATE_FORMAT(created_at,'%Y-%m') month,
                       SUM(commission_amount) commission
                       FROM commission_records
                       GROUP BY month ORDER BY month""")

    return ok(overview=c, monthly=monthly)


@bp.get("/api/admin/students")
@login_required("admin")
def students():
    return ok(students=query("""SELECT u.id, u.full_name, u.email, u.mobile,
        u.is_active, u.created_at, u.last_login_at,
        (SELECT COUNT(*) FROM bookings b
         WHERE b.student_id=u.id) bookings,
        (SELECT COUNT(*) FROM bookings b
         WHERE b.student_id=u.id AND b.status='completed') completed
        FROM users u
        WHERE u.role='student'
        ORDER BY u.created_at DESC"""))


@bp.get("/api/admin/tutors")
@login_required("admin")
def tutors():
    return ok(tutors=query("""SELECT u.id, u.full_name, u.email, u.mobile,
        u.is_active, u.created_at, t.city,
        t.highest_qualification, t.total_experience_years,
        t.is_verified, t.is_suspended, t.teaching_mode,
        t.individual_fee, t.group_enabled,
        (SELECT COUNT(*) FROM bookings b
         WHERE b.tutor_id=u.id AND b.status='completed') completed,
        EXISTS (
            SELECT 1 FROM featured_listings f
            WHERE f.tutor_id=u.id AND f.status='active'
            AND f.start_at<=NOW() AND f.end_at>NOW()
        ) is_featured
        FROM users u
        JOIN tutors t ON t.user_id=u.id
        ORDER BY u.created_at DESC"""))


@bp.get("/api/admin/tutors/<int:tid>")
@login_required("admin")
def tutor_review(tid):
    t = query("""SELECT u.id, u.full_name, u.email, u.mobile, t.*
                 FROM users u
                 JOIN tutors t ON t.user_id=u.id
                 WHERE u.id=%s""", (tid,), one=True)

    if not t:
        return fail("Tutor not found.", 404)

    t["subjects"] = query(
        "SELECT * FROM tutor_subjects WHERE tutor_id=%s", (tid,)
    )
    t["locations"] = query(
        "SELECT * FROM tutor_locations WHERE tutor_id=%s", (tid,)
    )
    t["availability"] = query(
        """SELECT * FROM tutor_availability
           WHERE tutor_id=%s
           ORDER BY day_of_week, start_time""",
        (tid,)
    )

    return ok(tutor=t)


@bp.post("/api/admin/users/<int:uid>/active")
@login_required("admin")
def set_active(uid):
    d = request.get_json(silent=True) or {}

    if "active" not in d or not isinstance(d["active"], bool):
        return fail("Please provide a valid active value.")

    u = query(
        "SELECT id, role FROM users WHERE id=%s",
        (uid,),
        one=True
    )

    if not u or u["role"] == "admin":
        return fail("User not found.", 404)

    active = 1 if d["active"] else 0

    execute(
        "UPDATE users SET is_active=%s WHERE id=%s",
        (active, uid)
    )

    log_activity(
        request.user["id"],
        "account_enabled" if active else "account_disabled",
        f"user #{uid}"
    )

    return ok(
        message="Account enabled." if active else "Account disabled."
    )


@bp.post("/api/admin/tutors/<int:tid>/flags")
@login_required("admin")
def tutor_flags(tid):
    d = request.get_json(silent=True) or {}

    if not query(
        "SELECT user_id FROM tutors WHERE user_id=%s",
        (tid,),
        one=True
    ):
        return fail("Tutor not found.", 404)

    if "verified" in d:
        execute(
            "UPDATE tutors SET is_verified=%s WHERE user_id=%s",
            (1 if d["verified"] else 0, tid)
        )

    if "suspended" in d:
        execute(
            "UPDATE tutors SET is_suspended=%s WHERE user_id=%s",
            (1 if d["suspended"] else 0, tid)
        )

    log_activity(
        request.user["id"],
        "tutor_reviewed",
        f"tutor #{tid} {d}"
    )

    return ok(message="Tutor updated.")


@bp.get("/api/admin/bookings")
@login_required("admin")
def bookings():
    where, args = [], []

    if request.args.get("status"):
        where.append("b.status=%s")
        args.append(request.args["status"])

    sql = """SELECT b.id, su.full_name student_name,
        tu.full_name tutor_name, b.subject, b.session_type, b.mode,
        b.session_date, b.start_time, b.end_time, b.amount,
        b.status, b.created_at,
        COALESCE(p.status,'unpaid') payment_status
        FROM bookings b
        JOIN users su ON su.id=b.student_id
        JOIN users tu ON tu.id=b.tutor_id
        LEFT JOIN payments p ON p.booking_id=b.id"""

    if where:
        sql += " WHERE " + " AND ".join(where)

    return ok(bookings=query(
        sql + " ORDER BY b.created_at DESC, b.id DESC LIMIT 300",
        args
    ))


@bp.post("/api/admin/bookings/<int:bid>/cancel")
@login_required("admin")
def booking_cancel(bid):
    d = request.get_json(silent=True) or {}

    try:
        cancel_booking(
            {"role": "admin", "id": request.user["id"]},
            bid,
            clean_text(d.get("reason"), 300)
        )
    except BookingError as e:
        return fail(e.message, e.status)

    log_activity(
        request.user["id"],
        "booking_cancelled",
        f"booking #{bid} by admin"
    )

    return ok(message="Booking cancelled.")


@bp.get("/api/admin/payments")
@login_required("admin")
def payments():
    return ok(payments=query("""SELECT p.id, p.booking_id,
        su.full_name student_name, tu.full_name tutor_name,
        p.amount, p.method, p.status, p.reference,
        p.paid_at, p.created_at,
        c.commission_percent, c.commission_amount, c.net_amount
        FROM payments p
        JOIN users su ON su.id=p.student_id
        JOIN users tu ON tu.id=p.tutor_id
        LEFT JOIN commission_records c ON c.payment_id=p.id
        ORDER BY p.created_at DESC LIMIT 300"""))


# ---------------- featured listings & packages ----------------

@bp.get("/api/admin/featured")
@login_required("admin")
def featured():
    listings = query("""SELECT f.id, f.tutor_id,
        u.full_name tutor_name, f.days, f.amount,
        f.payment_method, f.status, f.start_at, f.end_at,
        (f.status='active' AND f.start_at<=NOW()
         AND f.end_at>NOW()) AS is_live,
        (f.end_at<=NOW()) AS expired
        FROM featured_listings f
        JOIN users u ON u.id=f.tutor_id
        ORDER BY f.created_at DESC""")

    return ok(
        listings=listings,
        packages=query("SELECT * FROM featured_packages ORDER BY days")
    )


@bp.post("/api/admin/featured/grant")
@login_required("admin")
def featured_grant():
    d = request.get_json(silent=True) or {}

    tid = to_int(d.get("tutor_id"))
    days = to_int(d.get("days"))

    if not tid or not days or not 1 <= days <= 365:
        return fail("Choose a tutor and 1-365 days.")

    if not query(
        "SELECT user_id FROM tutors WHERE user_id=%s",
        (tid,),
        one=True
    ):
        return fail("Tutor not found.", 404)

    now = datetime.now()

    execute(
        """INSERT INTO featured_listings
        (tutor_id, days, amount, payment_method, reference, start_at, end_at)
        VALUES (%s,%s,0,'admin_grant','ADMIN',%s,%s)""",
        (tid, days, now, now + timedelta(days=days))
    )

    log_activity(
        request.user["id"],
        "featured_granted",
        f"tutor #{tid}, {days} days"
    )

    return ok(message="Featured listing added.")


@bp.post("/api/admin/featured/<int:fid>/cancel")
@login_required("admin")
def featured_cancel(fid):
    listing = query(
        "SELECT id FROM featured_listings WHERE id=%s",
        (fid,),
        one=True
    )

    if not listing:
        return fail("Featured listing not found.", 404)

    execute(
        "UPDATE featured_listings SET status='cancelled' WHERE id=%s",
        (fid,)
    )

    log_activity(
        request.user["id"],
        "featured_cancelled",
        f"listing #{fid}"
    )

    return ok(message="Featured listing cancelled.")


@bp.post("/api/admin/packages")
@login_required("admin")
def package_save():
    d = request.get_json(silent=True) or {}

    days = to_int(d.get("days"))
    price = to_float(d.get("price"))

    if not days or days < 1 or days > 365 or price is None or price < 0:
        return fail("Enter valid days and price.")

    active = 1 if d.get("is_active", True) else 0

    if to_int(d.get("id")):
        execute(
            """UPDATE featured_packages
               SET days=%s, price=%s, is_active=%s
               WHERE id=%s""",
            (days, price, active, to_int(d["id"]))
        )
    else:
        execute(
            """INSERT INTO featured_packages (days, price, is_active)
               VALUES (%s,%s,%s)""",
            (days, price, active)
        )

    log_activity(
        request.user["id"],
        "package_saved",
        f"{days} days / {price}"
    )

    return ok(message="Package saved.")


# ---------------- settings & activity ----------------

@bp.get("/api/admin/settings")
@login_required("admin")
def get_settings():
    return ok(
        commission_percent=float(
            get_setting("commission_percent", "10")
        )
    )


@bp.post("/api/admin/settings")
@login_required("admin")
def save_settings():
    pct = to_float(
        (request.get_json(silent=True) or {}).get("commission_percent")
    )

    if pct is None or not 0 <= pct <= 50:
        return fail("Commission must be between 0 and 50 percent.")

    execute(
        """INSERT INTO settings (name,value)
           VALUES ('commission_percent',%s)
           ON DUPLICATE KEY UPDATE value=VALUES(value)""",
        (str(pct),)
    )

    log_activity(
        request.user["id"],
        "commission_changed",
        f"{pct}% (applies to future completed classes)"
    )

    return ok(
        message="Commission updated. Past commission records keep "
                "the rate they were created with."
    )


@bp.get("/api/admin/activity")
@login_required("admin")
def activity():
    return ok(activity=query("""SELECT a.id, a.action, a.details,
        a.created_at, u.full_name, u.role
        FROM activity_log a
        LEFT JOIN users u ON u.id=a.user_id
        ORDER BY a.id DESC LIMIT 150"""))
