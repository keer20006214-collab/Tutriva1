"""Demo data for TUTRIVA.   Run:  python database/seed.py

It first CLEARS users/bookings/payments etc. (settings and featured package prices are kept),
then creates one admin, 8 tutors, 6 students and a realistic booking history with dates
relative to today, so dashboards always look alive.

Demo logins (all fake):
  Admin   admin@tutriva.com            password  Admin@123
  Tutors  <see list printed below>     password  Tutor@123
  Students log in with OTP using the email/mobile printed below (demo OTP mode shows the code).
"""
import os
import sys
from datetime import date, datetime, timedelta

import pymysql
from werkzeug.security import generate_password_hash

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import Config  # noqa: E402

conn = pymysql.connect(host=Config.DB_HOST, port=Config.DB_PORT, user=Config.DB_USER,
                       password=Config.DB_PASSWORD, database=Config.DB_NAME, charset="utf8mb4",
                       cursorclass=pymysql.cursors.DictCursor, autocommit=False)
cur = conn.cursor()
TODAY = date.today()
COMMISSION = 10.0

# ---------------------------------------------------------------- reset
cur.execute("SET FOREIGN_KEY_CHECKS=0")
for t in ("activity_log", "otp_codes", "reviews", "featured_listings", "commission_records", "payments",
          "group_participants", "bookings", "group_sessions", "tutor_availability", "tutor_locations",
          "tutor_subjects", "tutors", "students", "users"):
    cur.execute(f"TRUNCATE TABLE {t}")
cur.execute("SET FOREIGN_KEY_CHECKS=1")
cur.execute("REPLACE INTO settings (name,value) VALUES ('commission_percent', %s)", (str(COMMISSION),))


def user(role, name, email, mobile, pw=None):
    cur.execute("INSERT INTO users (role,full_name,email,mobile,password_hash,created_at) VALUES (%s,%s,%s,%s,%s,%s)",
                (role, name, email, mobile, generate_password_hash(pw) if pw else None,
                 datetime.now() - timedelta(days=90)))
    return cur.lastrowid


# ---------------------------------------------------------------- admin
user("admin", "TUTRIVA Admin", "admin@tutriva.com", "9000000000", "Admin@123")

# ---------------------------------------------------------------- tutors
# day: 0=Mon ... 6=Sun
TUTORS = [
 dict(name="Dr. Ananya Rao", email="ananya@demo.tutriva.test", mobile="9000000001", city="Bengaluru", loc="Indiranagar",
      qual="Ph.D.", college="Indian Institute of Science", spec="Physics", cert="CSIR-NET qualified", exp=9, mode="both",
      fee=600, gfee=350, cap=4, dur=60, verified=1,
      intro="Physics researcher turned teacher. I make tough ideas feel simple.",
      approach="Concept first, then problem solving, weekly doubt-clearing.",
      subjects=[("Physics", "Class 11-12 / JEE", 8, "Mechanics, optics, modern physics"), ("Mathematics", "Class 9-10", 5, "Algebra and geometry")],
      locs=[("Indiranagar", "Indiranagar Public Library", 12.9784, 77.6408, 4), ("Domlur", "Domlur Metro Station", 12.9610, 77.6387, 3)],
      slots=[(0, "18:00", "19:00"), (2, "18:00", "19:00"), (5, "10:00", "11:00"), (5, "11:00", "12:00")]),
 dict(name="Rahul Menon", email="rahul@demo.tutriva.test", mobile="9000000002", city="Bengaluru", loc="Koramangala",
      qual="M.Sc.", college="Christ University", spec="Mathematics", cert="", exp=6, mode="both",
      fee=500, gfee=300, cap=5, dur=60, verified=1,
      intro="Maths is a skill, not a talent. I help students build confidence step by step.",
      approach="Practice-heavy sessions with short weekly tests.",
      subjects=[("Mathematics", "Class 8-10", 6, "Algebra, geometry, trigonometry"), ("Mathematics", "Class 11-12", 4, "Calculus, vectors")],
      locs=[("Koramangala", "Koramangala Community Hall", 12.9352, 77.6245, 3)],
      slots=[(1, "17:00", "18:00"), (3, "17:00", "18:00"), (6, "09:00", "10:00"), (6, "10:00", "11:00")]),
 dict(name="Priya Sharma", email="priya@demo.tutriva.test", mobile="9000000003", city="Bengaluru", loc="Jayanagar",
      qual="M.A.", college="Bangalore University", spec="English Literature", cert="CELTA", exp=7, mode="offline",
      fee=400, gfee=0, cap=4, dur=60, verified=1, group=0,
      intro="English communication coach for school students and IELTS aspirants.",
      approach="Reading, speaking and writing practice in every class.",
      subjects=[("English", "Class 6-10", 7, "Grammar, writing, literature"), ("English", "IELTS", 3, "Speaking and writing bands")],
      locs=[("Jayanagar", "Jayanagar 4th Block Library", 12.9250, 77.5938, 5)],
      slots=[(0, "16:00", "17:00"), (2, "16:00", "17:00"), (4, "16:00", "17:00")]),
 dict(name="Karthik Iyer", email="karthik@demo.tutriva.test", mobile="9000000004", city="Bengaluru", loc="Whitefield",
      qual="B.Tech.", college="NIT Trichy", spec="Computer Science", cert="Google IT Certificate", exp=5, mode="online",
      fee=700, gfee=400, cap=6, dur=60, verified=1,
      intro="Software engineer who loves teaching programming from scratch.",
      approach="Build small projects every week. Screen-share live coding.",
      subjects=[("Python", "Beginner to Intermediate", 5, "Python basics, data structures"), ("Computer Science", "Class 11-12", 4, "CBSE CS with Python")],
      locs=[], slots=[(1, "20:00", "21:00"), (3, "20:00", "21:00"), (5, "16:00", "17:00")]),
 dict(name="Sneha Patil", email="sneha@demo.tutriva.test", mobile="9000000005", city="Bengaluru", loc="HSR Layout",
      qual="M.Sc.", college="Mount Carmel College", spec="Chemistry", cert="", exp=4, mode="both",
      fee=550, gfee=320, cap=4, dur=60, verified=0,
      intro="Chemistry and Biology made visual with models and experiments.",
      approach="Diagrams, mnemonics and previous-year questions.",
      subjects=[("Chemistry", "Class 11-12 / NEET", 4, "Organic and physical chemistry"), ("Biology", "Class 9-12", 3, "Botany and zoology basics")],
      locs=[("HSR Layout", "HSR Sector 2 Park", 12.9116, 77.6474, 3)],
      slots=[(2, "19:00", "20:00"), (4, "19:00", "20:00"), (5, "14:00", "15:00")]),
 dict(name="Mohammed Faisal", email="faisal@demo.tutriva.test", mobile="9000000006", city="Bengaluru", loc="Malleshwaram",
      qual="MBA", college="IIM Bangalore", spec="Finance", cert="CA Inter", exp=8, mode="both",
      fee=450, gfee=280, cap=5, dur=60, verified=1,
      intro="Accountancy, Economics and Business Studies for Class 11-12.",
      approach="Case-based learning with exam-focused practice.",
      subjects=[("Accountancy", "Class 11-12", 8, "Journal to final accounts"), ("Economics", "Class 11-12", 6, "Micro and macro")],
      locs=[("Malleshwaram", "Malleshwaram 8th Cross Library", 13.0035, 77.5710, 4)],
      slots=[(1, "18:00", "19:00"), (4, "18:00", "19:00"), (6, "16:00", "17:00")]),
 dict(name="Arjun Deshmukh", email="arjun@demo.tutriva.test", mobile="9000000007", city="Pune", loc="Kothrud",
      qual="B.Ed.", college="Savitribai Phule Pune University", spec="Science and Maths", cert="", exp=10, mode="offline",
      fee=350, gfee=200, cap=6, dur=60, verified=1,
      intro="Ten years of teaching Class 6-10 Maths and Science in Pune.",
      approach="Activity-based learning and regular revision.",
      subjects=[("Mathematics", "Class 6-10", 10, "All CBSE/State topics"), ("Science", "Class 6-10", 10, "Physics, chemistry, biology")],
      locs=[("Kothrud", "Kothrud Bus Depot Garden", 18.5074, 73.8077, 4)],
      slots=[(0, "17:00", "18:00"), (2, "17:00", "18:00"), (5, "09:00", "10:00")]),
 dict(name="Divya Krishnan", email="divya@demo.tutriva.test", mobile="9000000008", city="Chennai", loc="Adyar",
      qual="M.A.", college="University of Madras", spec="Hindi", cert="Hindi Prachar Sabha", exp=12, mode="online",
      fee=300, gfee=180, cap=6, dur=60, verified=0,
      intro="Hindi and Sanskrit tutor for school students across India.",
      approach="Story-based learning, daily-life conversation.",
      subjects=[("Hindi", "Class 5-10", 12, "Grammar and literature"), ("Sanskrit", "Class 6-10", 8, "Shlokas and grammar")],
      locs=[], slots=[(1, "19:00", "20:00"), (3, "19:00", "20:00"), (6, "11:00", "12:00")]),
]

T = {}   # tutor key -> dict with id
for i, t in enumerate(TUTORS, start=1):
    uid = user("tutor", t["name"], t["email"], t["mobile"], "Tutor@123")
    t["id"] = uid
    group = t.get("group", 1)
    cur.execute("""INSERT INTO tutors (user_id, city, locality, highest_qualification, college, specialization,
        certifications, total_experience_years, previous_experience, intro, teaching_approach, teaching_mode,
        individual_fee, group_enabled, group_fee, max_group_capacity, session_duration_minutes, is_verified)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                (uid, t["city"], t["loc"], t["qual"], t["college"], t["spec"], t["cert"], t["exp"],
                 f"{t['exp']} years of school and private tutoring.", t["intro"], t["approach"], t["mode"],
                 t["fee"], group, t["gfee"], t["cap"], t["dur"], t["verified"]))
    for name, level, yrs, desc in t["subjects"]:
        cur.execute("INSERT INTO tutor_subjects (tutor_id,subject_name,level,experience_years,description) VALUES (%s,%s,%s,%s,%s)",
                    (uid, name, level, yrs, desc))
    for area, label, lat, lng, rad in t["locs"]:
        cur.execute("INSERT INTO tutor_locations (tutor_id,city,area,label,latitude,longitude,travel_radius_km) VALUES (%s,%s,%s,%s,%s,%s,%s)",
                    (uid, t["city"], area, label, lat, lng, rad))
    for d, s, e in t["slots"]:
        cur.execute("INSERT INTO tutor_availability (tutor_id,day_of_week,start_time,end_time) VALUES (%s,%s,%s,%s)", (uid, d, s, e))
    T[i] = t

# ---------------------------------------------------------------- students
STUDENTS = [("Aarav Mehta", "aarav@demo.tutriva.test", "9100000001", "Class 12", "Bengaluru"),
            ("Diya Nair", "diya@demo.tutriva.test", "9100000002", "Class 10", "Bengaluru"),
            ("Rohan Gupta", "rohan@demo.tutriva.test", "9100000003", "Class 11", "Bengaluru"),
            ("Ishita Singh", "ishita@demo.tutriva.test", "9100000004", "Class 9", "Bengaluru"),
            ("Kabir Khan", "kabir@demo.tutriva.test", "9100000005", "B.Tech 1st year", "Pune"),
            ("Meera Joshi", "meera@demo.tutriva.test", "9100000006", "Class 8", "Chennai")]
S = {}
for i, (n, e, m, g, c) in enumerate(STUDENTS, start=1):
    uid = user("student", n, e, m)
    cur.execute("INSERT INTO students (user_id, grade_level, school, city, about) VALUES (%s,%s,%s,%s,%s)",
                (uid, g, "Demo School", c, "Preparing for exams and improving weak subjects."))
    S[i] = uid


# ---------------------------------------------------------------- bookings
def day_on(weekday, weeks_offset):
    """Date with the given weekday: weeks_offset<0 is in the past, >0 in the future."""
    base = TODAY + timedelta(weeks=weeks_offset)
    return base + timedelta(days=(weekday - base.weekday()) % 7 if weeks_offset >= 0 else -((base.weekday() - weekday) % 7))


def group_session(tk, subject, mode, d, start, end, status="open"):
    t = T[tk]
    cur.execute("""INSERT INTO group_sessions (tutor_id,subject,mode,session_date,start_time,end_time,capacity,fee_per_student,status)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""", (t["id"], subject, mode, d, start, end, t["cap"], t["gfee"], status))
    return cur.lastrowid


def booking(sk, tk, subject, mode, stype, d, start, end, status, pay=None, method="demo_upi", gid=None, rating=None):
    """pay: None | 'paid' | 'pending' | 'refunded'. Completed+paid bookings also get commission."""
    t, s = T[tk], S[sk]
    amount = t["gfee"] if stype == "group" else t["fee"]
    created = datetime.combine(d, datetime.min.time()) - timedelta(days=3, hours=-10)
    if d <= TODAY:
        created = min(created, datetime.now() - timedelta(hours=2))
    t_end = datetime.combine(d, datetime.strptime(end, "%H:%M").time())
    mins = int((datetime.strptime(end, "%H:%M") - datetime.strptime(start, "%H:%M")).total_seconds() // 60)
    loc = None
    if mode == "offline" and t["locs"]:
        loc = f"{t['locs'][0][0]} - {t['locs'][0][1]}"
    cur.execute("""INSERT INTO bookings (student_id,tutor_id,subject,mode,session_type,group_session_id,session_date,start_time,
        end_time,duration_minutes,amount,location_note,status,cancelled_by,created_at,responded_at,confirmed_at,completed_at,cancelled_at)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                (s, t["id"], subject, mode, stype, gid, d, start, end, mins, amount, loc, status,
                 "student" if status == "cancelled" else None, created,
                 created + timedelta(hours=3) if status != "pending" else None,
                 created + timedelta(hours=5) if status in ("confirmed", "completed") else None,
                 t_end if status == "completed" else None,
                 created + timedelta(hours=8) if status == "cancelled" else None))
    bid = cur.lastrowid
    if gid:
        pstat = {"pending": "requested", "accepted": "approved", "confirmed": "approved", "completed": "attended",
                 "rejected": "rejected", "cancelled": "cancelled"}[status]
        cur.execute("INSERT INTO group_participants (group_session_id,booking_id,student_id,status) VALUES (%s,%s,%s,%s)",
                    (gid, bid, s, pstat))
    if pay:
        cur.execute("""INSERT INTO payments (booking_id,student_id,tutor_id,amount,method,status,reference,created_at,paid_at)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                    (bid, s, t["id"], amount, method, pay, f"SEED-{bid:05d}", created + timedelta(hours=5),
                     created + timedelta(hours=5) if pay != "pending" else None))
        pid = cur.lastrowid
        if status == "completed" and pay == "paid":
            comm = round(float(amount) * COMMISSION / 100, 2)
            cur.execute("""INSERT INTO commission_records (booking_id,payment_id,tutor_id,gross_amount,commission_percent,
                           commission_amount,net_amount,created_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
                        (bid, pid, t["id"], amount, COMMISSION, comm, round(float(amount) - comm, 2), t_end))
    if rating:
        cur.execute("INSERT INTO reviews (booking_id,student_id,tutor_id,rating,comment,created_at) VALUES (%s,%s,%s,%s,%s,%s)",
                    (bid, s, t["id"], rating, ["Very clear explanations!", "Patient and well prepared.", "Helped me improve my marks.",
                                               "Great teacher, highly recommended."][bid % 4], t_end))
    return bid


# --- Tutor 1 (Ananya, Physics): long history, individual + group ------------
for w in range(-8, -1):                       # 7 weekly individual classes on Mondays
    booking(1, 1, "Physics", "online", "individual", day_on(0, w), "18:00", "19:00", "completed", "paid",
            ["demo_upi", "demo_online"][w % 2], rating=[5, 4, 5, 5, 4, 5, 5][w + 8 - 1 if w + 8 - 1 < 7 else 0])
for w in (-6, -3):                            # Saturday group classes (3 students each)
    gid = group_session(1, "Physics", "offline", day_on(5, w), "10:00", "11:00", "completed")
    for sk in (2, 3, 5):
        booking(sk, 1, "Physics", "offline", "group", day_on(5, w), "10:00", "11:00", "completed", "paid", gid=gid,
                rating=5 if sk == 3 else None)
booking(3, 1, "Physics", "online", "individual", day_on(2, -2), "18:00", "19:00", "completed", "paid", "demo_online", rating=4)
booking(4, 1, "Mathematics", "online", "individual", day_on(2, -1), "18:00", "19:00", "cancelled", "refunded")
# upcoming
booking(1, 1, "Physics", "online", "individual", day_on(0, 1), "18:00", "19:00", "confirmed", "paid")
gid = group_session(1, "Physics", "offline", day_on(5, 1), "10:00", "11:00")
booking(2, 1, "Physics", "offline", "group", day_on(5, 1), "10:00", "11:00", "confirmed", "paid", gid=gid)
booking(3, 1, "Physics", "offline", "group", day_on(5, 1), "10:00", "11:00", "pending", gid=gid)
booking(5, 1, "Physics", "online", "individual", day_on(2, 1), "18:00", "19:00", "pending")

# --- Tutor 2 (Rahul, Maths) -----------------------------------------------
for w in (-7, -5, -4, -2):
    booking(2, 2, "Mathematics", "online", "individual", day_on(1, w), "17:00", "18:00", "completed", "paid", "demo_upi",
            rating=5 if w == -2 else None)
booking(1, 2, "Mathematics", "offline", "individual", day_on(3, -3), "17:00", "18:00", "completed", "paid", "cash", rating=4)
booking(4, 2, "Mathematics", "online", "individual", day_on(3, -1), "17:00", "18:00", "completed", "paid", "demo_online")
booking(4, 2, "Mathematics", "online", "individual", day_on(1, 1), "17:00", "18:00", "rejected")
booking(1, 2, "Mathematics", "online", "individual", day_on(3, 1), "17:00", "18:00", "accepted")      # awaiting payment

# --- Tutor 3 (Priya, English; no groups) ----------------------------------
for w in (-5, -3, -1):
    booking(4, 3, "English", "offline", "individual", day_on(0, w), "16:00", "17:00", "completed", "paid", "cash", rating=5)
booking(5, 3, "English", "offline", "individual", day_on(2, -2), "16:00", "17:00", "completed", "paid", "demo_upi")
booking(5, 3, "English", "offline", "individual", day_on(4, 1), "16:00", "17:00", "cancelled", "refunded")
booking(2, 3, "English", "offline", "individual", day_on(2, 1), "16:00", "17:00", "confirmed", "paid", "demo_online")

# --- Tutor 4 (Karthik, Python, online) ------------------------------------
for w in (-6, -5, -4, -3):
    booking(5, 4, "Python", "online", "individual", day_on(1, w), "20:00", "21:00", "completed", "paid", "demo_online",
            rating=5 if w == -3 else None)
gid = group_session(4, "Python", "online", day_on(5, -2), "16:00", "17:00", "completed")
for sk in (3, 1, 6):
    booking(sk, 4, "Python", "online", "group", day_on(5, -2), "16:00", "17:00", "completed", "paid", "demo_upi", gid=gid,
            rating=4 if sk == 6 else None)
booking(6, 4, "Python", "online", "individual", day_on(3, 1), "20:00", "21:00", "pending")

# --- Others (some history so each tutor has data) --------------------------
for w in (-4, -2):
    booking(3, 5, "Chemistry", "offline", "individual", day_on(2, w), "19:00", "20:00", "completed", "paid", "demo_upi", rating=5)
booking(2, 6, "Accountancy", "offline", "individual", day_on(1, -3), "18:00", "19:00", "completed", "paid", "cash", rating=4)
booking(1, 6, "Economics", "online", "individual", day_on(4, -1), "18:00", "19:00", "completed", "paid", "demo_online", rating=5)
booking(5, 7, "Mathematics", "offline", "individual", day_on(0, -2), "17:00", "18:00", "completed", "paid", "cash", rating=4)
booking(6, 8, "Hindi", "online", "individual", day_on(1, -2), "19:00", "20:00", "completed", "paid", "demo_upi", rating=5)

# ---------------------------------------------------------------- featured listings
now = datetime.now()
cur.execute("SELECT id FROM featured_packages ORDER BY days")
pk = [r["id"] for r in cur.fetchall()]
cur.execute("INSERT INTO featured_listings (tutor_id,package_id,days,amount,payment_method,reference,start_at,end_at) VALUES (%s,%s,30,299,'demo_upi','FEAT-SEED1',%s,%s)",
            (T[1]["id"], pk[2], now - timedelta(days=5), now + timedelta(days=25)))
cur.execute("INSERT INTO featured_listings (tutor_id,package_id,days,amount,payment_method,reference,start_at,end_at) VALUES (%s,%s,7,99,'demo_online','FEAT-SEED2',%s,%s)",
            (T[4]["id"], pk[0], now - timedelta(days=2), now + timedelta(days=5)))
cur.execute("INSERT INTO featured_listings (tutor_id,package_id,days,amount,payment_method,reference,start_at,end_at) VALUES (%s,%s,15,179,'demo_upi','FEAT-SEED3',%s,%s)",
            (T[2]["id"], pk[1], now - timedelta(days=30), now - timedelta(days=15)))   # already expired

cur.execute("INSERT INTO activity_log (user_id, action, details) VALUES (NULL,'seed','Demo data loaded')")
conn.commit()

print("\nTUTRIVA demo data loaded.\n")
print("Admin   : admin@tutriva.com / Admin@123")
print("Tutors  : password Tutor@123  ->", ", ".join(t["email"] for t in TUTORS))
print("Students: log in with OTP ->", ", ".join(f"{s[1]} ({s[2]})" for s in STUDENTS))