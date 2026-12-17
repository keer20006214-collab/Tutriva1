
"""Public pages and the tutor search / discovery API."""

from datetime import datetime

from flask import Blueprint, render_template, request, session

from db import get_db, query
from services.booking_service import slot_state
from utils import fail, ok, to_float, to_int

bp = Blueprint("pages", __name__)

FEATURED_SQL = (
    "EXISTS (SELECT 1 FROM featured_listings fl "
    "WHERE fl.tutor_id=t.user_id AND fl.status='active' "
    "AND fl.start_at<=NOW() AND fl.end_at>NOW())"
)

DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


# ---------------- PAGES ----------------

@bp.get("/")
def index():
    return render_template("index.html")


@bp.get("/get-started")
def get_started():
    return render_template("get_started.html")


@bp.get("/student/login")
def student_login_page():
    return render_template("student_login.html")


@bp.get("/student/register")
def student_register_page():
    return render_template("student_register.html")


@bp.get("/tutor/login")
def tutor_login_page():
    return render_template("tutor_login.html")


@bp.get("/tutor/register")
def tutor_register_page():
    return render_template("tutor_register.html")


@bp.get("/admin/login")
def admin_login_page():
    return render_template("admin_login.html")


@bp.get("/find-tutors")
def find_tutors_page():
    return render_template("find_tutors.html")


@bp.get("/tutors/<int:tutor_id>")
def tutor_profile_page(tutor_id):
    return render_template("tutor_profile.html", tutor_id=tutor_id)


# ---------------- HELPERS ----------------

def _attach_details(rows):
    """Attach subjects, locations, availability and ratings to tutor rows."""

    if not rows:
        return rows

    ids = [r["id"] for r in rows]
    placeholders = ",".join(["%s"] * len(ids))

    subjects = query(
        f"""SELECT tutor_id, subject_name, level,
                   experience_years, description
            FROM tutor_subjects
            WHERE tutor_id IN ({placeholders})""",
        ids
    )

    locations = query(
        f"""SELECT tutor_id, city, area, label,
                   latitude, longitude, travel_radius_km
            FROM tutor_locations
            WHERE tutor_id IN ({placeholders})""",
        ids
    )

    availability = query(
        f"""SELECT tutor_id, day_of_week, start_time, end_time
            FROM tutor_availability
            WHERE tutor_id IN ({placeholders})
            ORDER BY day_of_week, start_time""",
        ids
    )

    ratings = query(
        f"""SELECT tutor_id,
                   ROUND(AVG(rating), 1) AS avg_rating,
                   COUNT(*) AS n
            FROM reviews
            WHERE tutor_id IN ({placeholders})
            GROUP BY tutor_id""",
        ids
    )

    ratings = {r["tutor_id"]: r for r in ratings}

    for tutor in rows:
        tutor["subjects"] = [
            s for s in subjects if s["tutor_id"] == tutor["id"]
        ]

        tutor["locations"] = [
            l for l in locations if l["tutor_id"] == tutor["id"]
        ]

        tutor["availability"] = [
            a for a in availability if a["tutor_id"] == tutor["id"]
        ]

        tutor["available_days"] = sorted({
            a["day_of_week"] for a in tutor["availability"]
        })

        tutor["rating"] = (
            float(ratings[tutor["id"]]["avg_rating"])
            if tutor["id"] in ratings else None
        )

        tutor["review_count"] = (
            ratings[tutor["id"]]["n"]
            if tutor["id"] in ratings else 0
        )

    return rows


# ---------------- COMMON TUTOR QUERY ----------------
# Admin verification is NOT required.
# Active and non-suspended tutor accounts are visible.

BASE_SELECT = f"""
    SELECT
        t.user_id AS id,
        u.full_name,
        t.photo,
        t.city,
        t.locality,
        t.highest_qualification,
        t.college,
        t.specialization,
        t.certifications,
        t.total_experience_years,
        t.intro,
        t.teaching_approach,
        t.previous_experience,
        t.teaching_mode,
        t.individual_fee,
        t.group_enabled,
        t.group_fee,
        t.max_group_capacity,
        t.session_duration_minutes,
        t.is_verified,
        {FEATURED_SQL} AS is_featured
    FROM tutors t
    JOIN users u ON u.id = t.user_id
    WHERE u.role = 'tutor'
      AND u.is_active = 1
      AND t.is_suspended = 0
"""


# ---------------- SEARCH TUTORS ----------------

@bp.get("/api/tutors")
def search_tutors():

    a = request.args
    where = []
    args = []

    # SUBJECT FILTER
    if a.get("subject"):
        where.append("""
            EXISTS (
                SELECT 1
                FROM tutor_subjects s
                WHERE s.tutor_id = t.user_id
                AND s.subject_name LIKE %s
            )
        """)
        args.append(f"%{a['subject'].strip()}%")

    # LEVEL FILTER
    if a.get("level"):
        where.append("""
            EXISTS (
                SELECT 1
                FROM tutor_subjects s
                WHERE s.tutor_id = t.user_id
                AND s.level LIKE %s
            )
        """)
        args.append(f"%{a['level'].strip()}%")

    # QUALIFICATION FILTER
    if a.get("qualification"):
        where.append("""
            (
                t.highest_qualification LIKE %s
                OR t.specialization LIKE %s
                OR t.college LIKE %s
                OR t.certifications LIKE %s
            )
        """)
        args += [f"%{a['qualification'].strip()}%"] * 4

    # EXPERIENCE FILTER
    experience = to_float(a.get("min_experience"))

    if experience is not None:
        where.append("t.total_experience_years >= %s")
        args.append(experience)

    # SESSION TYPE
    session_type = a.get("session_type")

    fee_column = (
        "t.group_fee"
        if session_type == "group"
        else "t.individual_fee"
    )

    if session_type == "group":
        where.append("t.group_enabled = 1")

    # MINIMUM FEE
    min_fee = to_float(a.get("min_fee"))

    if min_fee is not None:
        where.append(f"{fee_column} >= %s")
        args.append(min_fee)

    # MAXIMUM FEE
    max_fee = to_float(a.get("max_fee"))

    if max_fee is not None:
        where.append(f"{fee_column} <= %s")
        args.append(max_fee)

    # LEARNING MODE
    mode = a.get("mode")

    if mode in ("online", "offline"):
        where.append("t.teaching_mode IN (%s, 'both')")
        args.append(mode)

    # AVAILABILITY FILTER
    day = to_int(a.get("day"))
    time_from = a.get("time_from")

    if day is not None or time_from:

        conditions = ["av.tutor_id = t.user_id"]
        sub_args = []

        if day is not None:
            conditions.append("av.day_of_week = %s")
            sub_args.append(day)

        if time_from:
            conditions.append("av.start_time >= %s")
            sub_args.append(time_from[:5])

        where.append(
            "EXISTS (SELECT 1 FROM tutor_availability av WHERE "
            + " AND ".join(conditions)
            + ")"
        )

        args += sub_args

    # LOCATION FILTER
    if a.get("area"):

        like = f"%{a['area'].strip()}%"

        where.append("""
            (
                t.city LIKE %s
                OR t.locality LIKE %s
                OR EXISTS (
                    SELECT 1
                    FROM tutor_locations l
                    WHERE l.tutor_id = t.user_id
                    AND (
                        l.area LIKE %s
                        OR l.city LIKE %s
                        OR l.label LIKE %s
                    )
                )
            )
        """)

        args += [like] * 5

    # NEARBY SEARCH
    lat = to_float(a.get("lat"))
    lng = to_float(a.get("lng"))
    radius = to_float(a.get("radius_km"), 10)

    if lat is not None and lng is not None:

        where.append("""
            EXISTS (
                SELECT 1
                FROM tutor_locations l
                WHERE l.tutor_id = t.user_id
                AND l.latitude IS NOT NULL
                AND l.longitude IS NOT NULL
                AND 6371 * ACOS(
                    LEAST(
                        1,
                        COS(RADIANS(%s))
                        * COS(RADIANS(l.latitude))
                        * COS(RADIANS(l.longitude) - RADIANS(%s))
                        + SIN(RADIANS(%s))
                        * SIN(RADIANS(l.latitude))
                    )
                ) <= %s
            )
        """)

        args += [lat, lng, lat, radius]

        if not mode:
            where.append("t.teaching_mode IN ('offline', 'both')")

    # BUILD SQL
    sql = BASE_SELECT

    if where:
        sql += " AND " + " AND ".join(where)

    # SORTING
    sort = a.get("sort")

    order_options = {
        "fee_low": f"{fee_column} ASC",
        "fee_high": f"{fee_column} DESC",
        "experience": "t.total_experience_years DESC"
    }

    order = order_options.get(
        sort,
        "is_featured DESC, t.total_experience_years DESC"
    )

    sql += f" ORDER BY {order} LIMIT 60"

    rows = _attach_details(query(sql, args))

    # STUDENT FAVORITES
    if session.get("role") == "student" and rows:

        ids = [r["id"] for r in rows]
        placeholders = ",".join(["%s"] * len(ids))

        saved_rows = query(
            f"""SELECT tutor_id
                FROM tutor_favorites
                WHERE student_id = %s
                AND tutor_id IN ({placeholders})""",
            [session.get("user_id")] + ids
        )

        saved = {r["tutor_id"] for r in saved_rows}

        for tutor in rows:
            tutor["is_favorite"] = tutor["id"] in saved

    return ok(
        tutors=rows,
        count=len(rows)
    )


# ---------------- FEATURED TUTORS ----------------

@bp.get("/api/tutors/featured")
def featured_tutors():

    rows = query(
        BASE_SELECT
        + f" AND {FEATURED_SQL} ORDER BY RAND() LIMIT 6"
    )

    if len(rows) < 3:

        existing_ids = [r["id"] for r in rows] or [0]
        placeholders = ",".join(["%s"] * len(existing_ids))

        more = query(
            BASE_SELECT
            + f""" AND t.user_id NOT IN ({placeholders})
                  ORDER BY t.total_experience_years DESC
                  LIMIT %s""",
            existing_ids + [6 - len(rows)]
        )

        rows += more

    return ok(tutors=_attach_details(rows))


# ---------------- TUTOR DETAILS ----------------

@bp.get("/api/tutors/<int:tutor_id>")
def tutor_detail(tutor_id):

    rows = query(
        BASE_SELECT + " AND t.user_id = %s",
        (tutor_id,)
    )

    if not rows:
        return fail("Tutor not found.", 404)

    tutor = _attach_details(rows)[0]

    tutor["reviews"] = query(
        """SELECT
               r.rating,
               r.comment,
               r.created_at,
               u.full_name AS student_name
           FROM reviews r
           JOIN users u ON u.id = r.student_id
           WHERE r.tutor_id = %s
           ORDER BY r.created_at DESC
           LIMIT 10""",
        (tutor_id,)
    )

    result = query(
        """SELECT COUNT(*) AS c
           FROM bookings
           WHERE tutor_id = %s
           AND status = 'completed'""",
        (tutor_id,),
        one=True
    )

    tutor["classes_completed"] = result["c"]

    return ok(tutor=tutor)


# ---------------- TUTOR AVAILABLE SLOTS ----------------

@bp.get("/api/tutors/<int:tutor_id>/slots")
def tutor_slots(tutor_id):

    try:
        d = datetime.strptime(
            request.args.get("date", ""),
            "%Y-%m-%d"
        ).date()

    except ValueError:
        return fail("Pick a valid date.")

    tutor = query(
        """SELECT t.*
           FROM tutors t
           JOIN users u ON u.id = t.user_id
           WHERE t.user_id = %s
             AND u.role = 'tutor'
             AND u.is_active = 1
             AND t.is_suspended = 0""",
        (tutor_id,),
        one=True
    )

    if not tutor:
        return fail("Tutor not found.", 404)

    subject = request.args.get("subject")
    mode = request.args.get("mode")

    student_id = (
        session.get("user_id")
        if session.get("role") == "student"
        else None
    )

    now = datetime.now()
    slots = []

    with get_db().cursor() as cur:

        cur.execute(
            """SELECT start_time, end_time
               FROM tutor_availability
               WHERE tutor_id = %s
               AND day_of_week = %s
               ORDER BY start_time""",
            (tutor_id, d.weekday())
        )

        for s in cur.fetchall():

            from utils import fmt_time

            st = fmt_time(s["start_time"])
            en = fmt_time(s["end_time"])

            past = (
                d < now.date()
                or (
                    d == now.date()
                    and st <= now.strftime("%H:%M")
                )
            )

            state = slot_state(
                cur,
                tutor,
                d,
                st,
                en,
                subject,
                mode,
                student_id
            )

            slots.append({
                "start_time": st,
                "end_time": en,
                "past": past,
                "individual_available": state["individual"],
                "group": state["group"],
                "already_booked_by_you": state["mine"]
            })

    return ok(
        slots=slots,
        group_enabled=bool(tutor["group_enabled"])
    )


# ---------------- PAGE METADATA ----------------

@bp.get("/api/meta")
def meta():

    subjects = query(
        """SELECT DISTINCT subject_name
           FROM tutor_subjects
           ORDER BY subject_name"""
    )

    cities = query(
        """SELECT DISTINCT city
           FROM tutors
           WHERE city IS NOT NULL
           ORDER BY city"""
    )

    stats = query(
        """SELECT
               (SELECT COUNT(*) FROM users
                WHERE role = 'student') AS students,
               (SELECT COUNT(*) FROM tutors) AS tutors,
               (SELECT COUNT(*) FROM bookings
                WHERE status = 'completed') AS classes""",
        one=True
    )

    return ok(
        subjects=[s["subject_name"] for s in subjects],
        cities=[c["city"] for c in cities],
        stats=stats
    )


# ---------------- FEATURED PACKAGES ----------------

@bp.get("/api/featured-packages")
def public_packages():

    return ok(
        packages=query(
            """SELECT id, days, price
               FROM featured_packages
               WHERE is_active = 1
               ORDER BY days"""
        )
    )
