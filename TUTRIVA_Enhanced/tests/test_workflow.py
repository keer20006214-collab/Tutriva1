"""End-to-end tests of the TUTRIVA backend against a REAL MySQL database.

Run from the project folder:   python -m unittest tests.test_workflow -v

It creates a separate database called  tutriva_test  (your real data is never touched).
Uses the DB_* values from your .env / environment.
"""
import io
import json
import os
import subprocess
import sys
import threading
import unittest
from datetime import date, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ["DB_NAME"] = "tutriva_test"
os.environ["OTP_MODE"] = "demo"
os.environ["ALLOW_EARLY_COMPLETION"] = "true"

import pymysql  # noqa: E402
from config import Config  # noqa: E402


def build_test_db():
    sql = open(os.path.join(ROOT, "database", "schema.sql"), encoding="utf8").read()
    sql = sql.replace("CREATE DATABASE IF NOT EXISTS tutriva", "CREATE DATABASE IF NOT EXISTS tutriva_test") \
             .replace("USE tutriva;", "USE tutriva_test;")
    conn = pymysql.connect(host=Config.DB_HOST, port=Config.DB_PORT, user=Config.DB_USER,
                           password=Config.DB_PASSWORD, autocommit=True)
    cur = conn.cursor()
    sql = "\n".join(l for l in sql.splitlines() if not l.strip().startswith("--"))
    for stmt in (s.strip() for s in sql.split(";")):
        if stmt:
            cur.execute(stmt)
    conn.close()


build_test_db()
from app import create_app  # noqa: E402
from db import query  # noqa: E402

H = {"X-Requested-With": "TUTRIVA"}
TOMORROW = date.today() + timedelta(days=1)
DAY = TOMORROW.weekday()


def post(c, url, data=None):
    return c.post(url, data=json.dumps(data or {}), content_type="application/json", headers=H)


class Base(unittest.TestCase):
    counter = 0

    @classmethod
    def setUpClass(cls):
        cls.app = create_app()

    def client(self):
        return self.app.test_client()

    def q(self, sql, args=None, one=False):
        with self.app.app_context():
            return query(sql, args, one)

    def new_student(self, name="Test Student"):
        Base.counter += 1
        n = Base.counter
        c = self.client()
        email, mobile = f"s{n}@t.test", f"98000{n:05d}"
        r = post(c, "/api/student/register", {"full_name": name, "email": email, "mobile": mobile}).get_json()
        self.assertTrue(r["ok"], r)
        r = post(c, "/api/otp/request", {"channel": "mobile", "identifier": mobile}).get_json()
        self.assertTrue(r["demo"] and r["demo_otp"])
        r = post(c, "/api/otp/verify", {"channel": "mobile", "identifier": mobile, "otp": r["demo_otp"]}).get_json()
        self.assertEqual(r["redirect"], "/student/dashboard")
        return c

    def new_tutor(self, group=True, cap=2, fee=500, mode="both"):
        Base.counter += 1
        n = Base.counter
        profile = {"subjects": [{"subject_name": "Physics", "level": "Class 11", "experience_years": 3, "description": "x"}],
                   "locations": [{"city": "Bengaluru", "area": "Indiranagar", "label": "Library", "latitude": 12.97,
                                  "longitude": 77.64, "travel_radius_km": 3}],
                   "availability": [{"day_of_week": d, "start_time": "18:00", "end_time": "19:00"} for d in range(7)] +
                                   [{"day_of_week": d, "start_time": "19:00", "end_time": "20:00"} for d in range(7)]}
        form = {"full_name": "Tutor Test", "email": f"t{n}@t.test", "mobile": f"97000{n:05d}", "password": "Password1",
                "confirm_password": "Password1", "city": "Bengaluru", "highest_qualification": "M.Sc.", "college": "IISc",
                "specialization": "Physics", "total_experience_years": "5", "teaching_mode": mode,
                "individual_fee": str(fee), "group_enabled": "1" if group else "0", "group_fee": "300",
                "max_group_capacity": str(cap), "session_duration_minutes": "60", "profile_json": json.dumps(profile)}
        c = self.client()
        r = c.post("/api/tutor/register", data=form, headers=H, content_type="multipart/form-data").get_json()
        self.assertTrue(r["ok"], r)
        uid = self.q("SELECT id FROM users WHERE email=%s", (f"t{n}@t.test",), one=True)["id"]
        return c, uid

    def book(self, c, tutor_id, stype="individual", start="18:00", end="19:00", mode="online"):
        return post(c, "/api/bookings", {"tutor_id": tutor_id, "subject": "Physics", "mode": mode, "session_type": stype,
                                         "session_date": TOMORROW.isoformat(), "start_time": start, "end_time": end})


class TestWorkflow(Base):
    def test_full_workflow(self):
        tc, tid = self.new_tutor()
        sc = self.new_student("Asha Verma")
        # search finds the tutor, and does not leak email/mobile
        r = sc.get("/api/tutors?subject=Physics&mode=online").get_json()
        self.assertIn(tid, [t["id"] for t in r["tutors"]])
        self.assertNotIn("email", r["tutors"][0]); self.assertNotIn("mobile", r["tutors"][0])
        # slot availability
        s = sc.get(f"/api/tutors/{tid}/slots?date={TOMORROW}&subject=Physics&mode=online").get_json()
        self.assertEqual(len(s["slots"]), 2)
        # book (individual)
        r = self.book(sc, tid).get_json(); self.assertTrue(r["ok"], r); bid = r["booking_id"]
        self.assertEqual(self.q("SELECT status FROM bookings WHERE id=%s", (bid,), one=True)["status"], "pending")
        # cannot pay before acceptance
        self.assertEqual(post(sc, f"/api/bookings/{bid}/pay", {"method": "demo_upi"}).status_code, 409)
        # tutor sees request and accepts
        self.assertEqual(len(tc.get("/api/tutor/requests").get_json()["pending"]), 1)
        self.assertTrue(post(tc, f"/api/tutor/bookings/{bid}/accept").get_json()["ok"])
        # student pays (demo) -> confirmed
        r = post(sc, f"/api/bookings/{bid}/pay", {"method": "demo_upi"}).get_json(); self.assertEqual(r["status"], "paid")
        self.assertEqual(self.q("SELECT status FROM bookings WHERE id=%s", (bid,), one=True)["status"], "confirmed")
        # duplicate payment rejected
        self.assertEqual(post(sc, f"/api/bookings/{bid}/pay", {"method": "demo_online"}).status_code, 409)
        # complete -> commission 10%
        self.assertTrue(post(tc, f"/api/tutor/bookings/{bid}/complete").get_json()["ok"])
        self.assertEqual(post(tc, f"/api/tutor/bookings/{bid}/complete").status_code, 409)   # not twice
        c = self.q("SELECT * FROM commission_records WHERE booking_id=%s", (bid,))
        self.assertEqual(len(c), 1)
        self.assertEqual((float(c[0]["gross_amount"]), float(c[0]["commission_amount"]), float(c[0]["net_amount"])), (500.0, 50.0, 450.0))
        # student dashboard
        d = sc.get("/api/student/dashboard").get_json()
        self.assertEqual((d["stats"]["total"], d["stats"]["completed"], d["stats"]["spent"]), (1, 1, 500.0))
        self.assertEqual(d["stats"]["first_completed"], TOMORROW.isoformat())
        self.assertEqual(d["stats"]["latest_booked_tutor"]["tutor_id"], tid)
        h = sc.get("/api/student/bookings?status=completed").get_json()["bookings"]
        self.assertEqual((h[0]["payment_status"], h[0]["amount_paid"], h[0]["duration_minutes"]), ("paid", 500.0, 60))
        # tutor dashboard / history / earnings
        d = tc.get("/api/tutor/dashboard").get_json()
        self.assertEqual((d["stats"]["completed"], d["stats"]["students_taught"]), (1, 1))
        self.assertEqual((d["earnings"]["gross"], d["earnings"]["commission"], d["earnings"]["net"]), (500.0, 50.0, 450.0))
        self.assertEqual(d["earnings"]["individual_gross"], 500.0); self.assertEqual(d["earnings"]["group_gross"], 0.0)
        hist = tc.get("/api/tutor/history?payment_status=paid&session_type=individual").get_json()["history"]
        self.assertEqual((hist[0]["commission_amount"], hist[0]["net_amount"]), (50.0, 450.0))
        # tutor changes fee: old record keeps original amount
        self.assertEqual(self.q("SELECT amount FROM bookings WHERE id=%s", (bid,), one=True)["amount"], 500)
        p = tc.get("/api/tutor/profile").get_json()["profile"]
        form = {k: ("" if v is None else str(v)) for k, v in p.items() if not isinstance(v, (list, dict))}
        form["individual_fee"] = "900"; form["group_enabled"] = "1"
        form["profile_json"] = json.dumps({"subjects": p["subjects"], "locations": p["locations"], "availability": p["availability"]})
        r = tc.post("/api/tutor/profile", data=form, headers=H, content_type="multipart/form-data").get_json()
        self.assertTrue(r["ok"], r)
        self.assertEqual(float(self.q("SELECT amount FROM bookings WHERE id=%s", (bid,), one=True)["amount"]), 500.0)
        self.assertEqual(float(self.q("SELECT individual_fee FROM tutors WHERE user_id=%s", (tid,), one=True)["individual_fee"]), 900.0)

    def test_double_booking_blocked(self):
        tc, tid = self.new_tutor()
        a, b = self.new_student(), self.new_student()
        self.assertTrue(self.book(a, tid).get_json()["ok"])
        r = self.book(b, tid); self.assertEqual(r.status_code, 409)
        # group not offered on an individually-booked slot
        self.assertEqual(self.book(b, tid, "group").status_code, 409)
        # other slot still free
        self.assertTrue(self.book(b, tid, start="19:00", end="20:00").get_json()["ok"])
        # a student cannot book two overlapping classes with different tutors
        tc2, tid2 = self.new_tutor()
        self.assertEqual(self.book(a, tid2).status_code, 409)

    def test_group_rules_and_capacity(self):
        tc, tid = self.new_tutor(cap=2)
        nogroup_c, nogroup = self.new_tutor(group=False)
        s1, s2, s3 = self.new_student(), self.new_student(), self.new_student()
        self.assertEqual(self.book(s1, nogroup, "group").status_code, 400)       # tutor has not enabled groups
        b1 = self.book(s1, tid, "group").get_json()["booking_id"]
        self.assertTrue(self.book(s2, tid, "group").get_json()["ok"])
        r = self.book(s3, tid, "group"); self.assertEqual(r.status_code, 409)    # capacity 2
        sl = s3.get(f"/api/tutors/{tid}/slots?date={TOMORROW}&subject=Physics&mode=online").get_json()["slots"][0]
        self.assertEqual((sl["group"]["participants"], sl["group"]["seats_left"], sl["individual_available"]), (2, 0, False))
        # rejection frees a seat
        post(tc, f"/api/tutor/bookings/{b1}/reject")
        self.assertTrue(self.book(s3, tid, "group").get_json()["ok"])
        self.assertEqual(self.q("SELECT COUNT(*) c FROM group_participants gp JOIN bookings b ON b.id=gp.booking_id "
                                "WHERE b.tutor_id=%s AND b.status IN ('pending','accepted','confirmed')", (tid,), one=True)["c"], 2)

    def test_last_seat_race(self):
        tc, tid = self.new_tutor(cap=2)
        students = [self.new_student() for _ in range(6)]
        results, barrier = [], threading.Barrier(6)

        def go(c):
            barrier.wait()
            results.append(self.book(c, tid, "group").status_code)
        ts = [threading.Thread(target=go, args=(c,)) for c in students]
        [t.start() for t in ts]; [t.join() for t in ts]
        self.assertEqual(sorted(results), [200] * 2 + [409] * 4, results)
        self.assertEqual(self.q("SELECT COUNT(*) c FROM bookings WHERE tutor_id=%s", (tid,), one=True)["c"], 2)

    def test_group_completion_commission_per_student(self):
        tc, tid = self.new_tutor(cap=3)
        ss = [self.new_student() for _ in range(3)]
        ids = [self.book(c, tid, "group").get_json()["booking_id"] for c in ss]
        for c, bid in zip(ss[:2], ids[:2]):                      # third student never pays
            post(tc, f"/api/tutor/bookings/{bid}/accept")
            post(c, f"/api/bookings/{bid}/pay", {"method": "demo_online"})
        post(tc, f"/api/tutor/bookings/{ids[2]}/accept")
        self.assertEqual(post(tc, f"/api/tutor/bookings/{ids[0]}/complete").status_code, 409)   # must use group complete
        gid = self.q("SELECT group_session_id g FROM bookings WHERE id=%s", (ids[0],), one=True)["g"]
        self.assertTrue(post(tc, f"/api/tutor/group-sessions/{gid}/complete").get_json()["ok"])
        self.assertEqual(post(tc, f"/api/tutor/group-sessions/{gid}/complete").status_code, 409)
        com = self.q("SELECT * FROM commission_records WHERE tutor_id=%s", (tid,))
        self.assertEqual(len(com), 2)
        self.assertTrue(all(float(c["gross_amount"]) == 300 and float(c["commission_amount"]) == 30 for c in com))
        self.assertEqual(self.q("SELECT status FROM bookings WHERE id=%s", (ids[2],), one=True)["status"], "cancelled")
        e = tc.get("/api/tutor/dashboard").get_json()["earnings"]
        self.assertEqual((e["group_gross"], e["individual_gross"], e["net"]), (600.0, 0.0, 540.0))

    def test_cash_flow_and_cancel_refund(self):
        tc, tid = self.new_tutor()
        sc = self.new_student()
        bid = self.book(sc, tid).get_json()["booking_id"]
        post(tc, f"/api/tutor/bookings/{bid}/accept")
        r = post(sc, f"/api/bookings/{bid}/pay", {"method": "cash"}).get_json(); self.assertEqual(r["status"], "pending")
        self.assertEqual(post(tc, f"/api/tutor/bookings/{bid}/complete").status_code, 409)      # not paid yet
        self.assertTrue(post(tc, f"/api/tutor/bookings/{bid}/cash-received").get_json()["ok"])
        self.assertTrue(post(sc, f"/api/student/bookings/{bid}/cancel").get_json()["ok"])
        self.assertEqual(self.q("SELECT status FROM payments WHERE booking_id=%s", (bid,), one=True)["status"], "refunded")
        self.assertEqual(self.q("SELECT COUNT(*) c FROM commission_records WHERE booking_id=%s", (bid,), one=True)["c"], 0)
        # slot is free again
        self.assertTrue(self.book(self.new_student(), tid).get_json()["ok"])

    def test_privacy_and_roles(self):
        tc, tid = self.new_tutor()
        a, b = self.new_student(), self.new_student()
        other_tc, other_tid = self.new_tutor()
        bid = self.book(a, tid).get_json()["booking_id"]
        self.assertEqual(post(b, f"/api/student/bookings/{bid}/cancel").status_code, 404)       # not b's booking
        self.assertEqual(post(other_tc, f"/api/tutor/bookings/{bid}/accept").status_code, 404)  # not other tutor's
        self.assertEqual(b.get("/api/student/bookings").get_json()["bookings"], [])
        self.assertEqual(a.get("/api/tutor/dashboard").status_code, 403)                          # role check
        self.assertEqual(tc.get("/api/student/dashboard").status_code, 403)
        self.assertEqual(a.get("/api/admin/overview").status_code, 403)
        self.assertEqual(self.client().get("/api/student/dashboard").status_code, 401)
        self.assertEqual(self.client().post("/api/logout").status_code, 400)                      # CSRF header required

    def test_otp_rules(self):
        c = self.client()
        self.assertEqual(post(c, "/api/otp/request", {"channel": "email", "identifier": "nobody@x.com"}).status_code, 404)
        s = self.new_student()
        email = self.q("SELECT email FROM users WHERE role='student' ORDER BY id DESC LIMIT 1", one=True)["email"]
        r = post(self.client(), "/api/otp/request", {"channel": "email", "identifier": email}).get_json()
        bad = post(self.client(), "/api/otp/verify", {"channel": "email", "identifier": email, "otp": "000000"})
        self.assertEqual(bad.status_code, 400)
        ok_ = post(self.client(), "/api/otp/verify", {"channel": "email", "identifier": email, "otp": r["demo_otp"]})
        self.assertEqual(ok_.status_code, 200)
        self.assertEqual(post(self.client(), "/api/otp/verify", {"channel": "email", "identifier": email, "otp": r["demo_otp"]}).status_code, 400)  # reuse

    def test_featured_and_admin(self):
        tc, tid = self.new_tutor()
        ac = self.client()
        with self.app.app_context():
            from db import execute
            from werkzeug.security import generate_password_hash
            execute("INSERT IGNORE INTO users (role,full_name,email,mobile,password_hash) VALUES ('admin','Admin','a@t.test','9999999999',%s)",
                    (generate_password_hash("Admin@123"),))
        self.assertTrue(post(ac, "/api/admin/login", {"identifier": "a@t.test", "password": "Admin@123"}).get_json()["ok"])
        pk = tc.get("/api/tutor/featured").get_json()["packages"]
        self.assertEqual([float(p["price"]) for p in pk], [99.0, 179.0, 299.0])
        self.assertTrue(post(tc, "/api/tutor/featured", {"package_id": pk[0]["id"], "method": "demo_upi"}).get_json()["ok"])
        ts = self.client().get("/api/tutors?subject=Physics").get_json()["tutors"]
        self.assertTrue(next(t for t in ts if t["id"] == tid)["is_featured"])
        # expiry: push end_at into the past -> no longer featured
        self.q("UPDATE featured_listings SET end_at = NOW() - INTERVAL 1 MINUTE WHERE tutor_id=%s", (tid,))
        ts = self.client().get("/api/tutors?subject=Physics").get_json()["tutors"]
        self.assertFalse(next(t for t in ts if t["id"] == tid)["is_featured"])
        # admin overview numbers equal database totals
        o = ac.get("/api/admin/overview").get_json()["overview"]
        db = self.q("SELECT (SELECT COUNT(*) FROM bookings) b, (SELECT COALESCE(SUM(commission_amount),0) FROM commission_records) c, "
                    "(SELECT COALESCE(SUM(amount),0) FROM featured_listings WHERE status='active') f", one=True)
        self.assertEqual((o["bookings"], o["commission_revenue"], o["featured_revenue"]), (db["b"], float(db["c"]), float(db["f"])))
        self.assertEqual(o["total_revenue"], round(o["commission_revenue"] + o["featured_revenue"], 2))
        self.assertTrue(post(ac, "/api/admin/settings", {"commission_percent": 12}).get_json()["ok"])
        self.assertEqual(post(ac, "/api/admin/settings", {"commission_percent": 80}).status_code, 400)
        post(ac, "/api/admin/settings", {"commission_percent": 10})

    def test_qualification_search_and_optional_experience(self):
        tc, tid = self.new_tutor()
        client = self.client()
        for term in ("M.Sc.", "Physics", "IISc"):
            result = client.get("/api/tutors?qualification=" + term).get_json()["tutors"]
            self.assertIn(tid, [t["id"] for t in result])
        result = client.get("/api/tutors?qualification=M.Sc.&min_experience=").get_json()["tutors"]
        self.assertIn(tid, [t["id"] for t in result])

    def test_location_search(self):
        tc, tid = self.new_tutor()
        near = self.client().get("/api/tutors?lat=12.972&lng=77.641&radius_km=5").get_json()["tutors"]
        self.assertIn(tid, [t["id"] for t in near])
        far = self.client().get("/api/tutors?lat=19.07&lng=72.87&radius_km=5").get_json()["tutors"]
        self.assertNotIn(tid, [t["id"] for t in far])
        area = self.client().get("/api/tutors?area=Indiranagar").get_json()["tutors"]
        self.assertIn(tid, [t["id"] for t in area])


    def test_favorites_notifications_and_cancellation_reason(self):
        tc, tid = self.new_tutor()
        sc = self.new_student()
        # A student can save and remove a tutor; another student's data is isolated.
        sr = sc.get(f"/api/tutors?qualification=IISc").get_json()
        row = next(t for t in sr["tutors"] if t["id"] == tid)
        self.assertFalse(row.get("is_favorite", False))
        self.assertTrue(post(sc, f"/api/student/favorites/{tid}").get_json()["ok"])
        self.assertEqual(sc.get("/api/student/favorites").get_json()["favorites"][0]["tutor_id"], tid)
        marked = next(t for t in sc.get("/api/tutors?qualification=IISc").get_json()["tutors"] if t["id"] == tid)
        self.assertTrue(marked["is_favorite"])
        # Booking creation and cancellation create notifications for the tutor.
        bid = self.book(sc, tid).get_json()["booking_id"]
        self.assertTrue(post(sc, f"/api/student/bookings/{bid}/cancel", {"reason": "Schedule changed"}).get_json()["ok"])
        reason = self.q("SELECT cancellation_reason FROM bookings WHERE id=%s", (bid,), one=True)["cancellation_reason"]
        self.assertEqual(reason, "Schedule changed")
        ns = tc.get("/api/notifications").get_json()["notifications"]
        self.assertTrue(any("New booking request" == n["title"] for n in ns))
        self.assertTrue(any("Booking cancelled" == n["title"] and "Schedule changed" in n["message"] for n in ns))
        self.assertTrue(post(sc, f"/api/notifications/read-all").get_json()["ok"])
        self.assertEqual(sc.get("/api/notifications").get_json()["unread"], 0)
        sc.delete(f"/api/student/favorites/{tid}", headers=H)
        self.assertEqual(sc.get("/api/student/favorites").get_json()["favorites"], [])

if __name__ == "__main__":
    unittest.main()
