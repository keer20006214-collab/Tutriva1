"""Registration, OTP login (students), password login (tutors/admin), logout."""
import hashlib
import hmac
import secrets
import time
from datetime import datetime, timedelta

import pymysql
from flask import Blueprint, current_app, request, session
from werkzeug.security import check_password_hash, generate_password_hash

from db import execute, query, transaction
from services.otp_sender import DeliveryError, deliver_otp
from services.tutor_profile import ProfileError, parse_profile, save_photo, write_profile
from utils import (clean_mobile, clean_text, current_user, fail, log_activity, ok,
                   valid_email)

bp = Blueprint("auth", __name__, url_prefix="/api")

_login_attempts = {}          # simple in-memory throttle for password logins


def _throttled(key, limit=6, window=600):
    now = time.time()
    hits = [t for t in _login_attempts.get(key, []) if now - t < window]
    _login_attempts[key] = hits
    return len(hits) >= limit


def _note_attempt(key):
    _login_attempts.setdefault(key, []).append(time.time())


def _hash_otp(otp):
    key = current_app.config["SECRET_KEY"].encode()
    return hmac.new(key, otp.encode(), hashlib.sha256).hexdigest()


def _start_session(user):
    session.clear()
    session["user_id"] = user["id"]
    session["role"] = user["role"]
    session.permanent = False
    execute("UPDATE users SET last_login_at=NOW() WHERE id=%s", (user["id"],))
    log_activity(user["id"], "login", f"{user['role']} logged in")


def _find_user(identifier, role):
    identifier = (identifier or "").strip()
    mobile = clean_mobile(identifier)
    if "@" in identifier:
        return query("SELECT * FROM users WHERE email=%s AND role=%s", (identifier.lower(), role), one=True)
    if mobile:
        return query("SELECT * FROM users WHERE mobile=%s AND role=%s", (mobile, role), one=True)
    return None


@bp.get("/me")
def me():
    u = current_user()
    return ok(user=u)


@bp.post("/logout")
def logout():
    session.clear()
    return ok()


# ---------------- Student ----------------
@bp.post("/student/register")
def student_register():
    d = request.get_json(silent=True) or {}
    name = clean_text(d.get("full_name"), 120)
    email = clean_text(d.get("email"), 150).lower()
    mobile = clean_mobile(d.get("mobile"))
    if len(name) < 2:
        return fail("Please enter your full name.")
    if not valid_email(email):
        return fail("Please enter a valid email address.")
    if not mobile:
        return fail("Enter a valid 10-digit Indian mobile number.")
    if query("SELECT id FROM users WHERE email=%s OR mobile=%s", (email, mobile), one=True):
        return fail("An account with this email or mobile already exists. Please log in.", 409)
    try:
        with transaction() as cur:
            cur.execute("INSERT INTO users (role, full_name, email, mobile) VALUES ('student',%s,%s,%s)",
                        (name, email, mobile))
            cur.execute("INSERT INTO students (user_id) VALUES (%s)", (cur.lastrowid,))
    except pymysql.err.IntegrityError:
        return fail("An account with this email or mobile already exists.", 409)
    return ok(message="Account created. Verify with an OTP to continue.", email=email, mobile=mobile)


@bp.post("/otp/request")
def otp_request():
    d = request.get_json(silent=True) or {}
    channel = d.get("channel")
    if channel not in ("email", "mobile"):
        return fail("Choose email or mobile OTP.")
    raw = clean_text(d.get("identifier"), 150)
    identifier = raw.lower() if channel == "email" else clean_mobile(raw)
    if (channel == "email" and not valid_email(identifier)) or not identifier:
        return fail("Enter a valid email address." if channel == "email" else "Enter a valid 10-digit mobile number.")
    user = _find_user(identifier, "student")
    if not user or not user["is_active"]:
        return fail("No active student account found. Please register first.", 404)
    recent = query("SELECT COUNT(*) c FROM otp_codes WHERE identifier=%s AND created_at > NOW() - INTERVAL 10 MINUTE",
                   (identifier,), one=True)["c"]
    if recent >= 5:
        return fail("Too many OTP requests. Please wait a few minutes.", 429)

    otp = f"{secrets.randbelow(1000000):06d}"
    try:
        info = deliver_otp(channel, identifier, otp)
    except DeliveryError as exc:
        return fail(str(exc), 503)
    expiry = current_app.config["OTP_EXPIRY_MINUTES"]
    execute("UPDATE otp_codes SET used=1 WHERE identifier=%s AND used=0", (identifier,))
    execute("INSERT INTO otp_codes (channel, identifier, otp_hash, expires_at) VALUES (%s,%s,%s,%s)",
            (channel, identifier, _hash_otp(otp), datetime.now() + timedelta(minutes=expiry)))
    resp = {"message": info["message"], "demo": info["demo"], "expires_in_minutes": expiry}
    if info["demo"]:
        resp["demo_otp"] = otp           # ONLY in demo mode
    return ok(**resp)


@bp.post("/otp/verify")
def otp_verify():
    d = request.get_json(silent=True) or {}
    channel = d.get("channel")
    if channel not in ("email", "mobile"):
        return fail("Choose email or mobile OTP.")
    raw = clean_text(d.get("identifier"), 150)
    identifier = raw.lower() if channel == "email" else clean_mobile(raw)
    otp = clean_text(d.get("otp"), 6)
    row = query("SELECT * FROM otp_codes WHERE identifier=%s AND used=0 ORDER BY id DESC LIMIT 1",
                (identifier,), one=True) if identifier else None
    if not row or row["expires_at"] < datetime.now():
        return fail("OTP expired or not requested. Please request a new one.", 400)
    if row["attempts"] >= 5:
        return fail("Too many wrong attempts. Please request a new OTP.", 429)
    if not hmac.compare_digest(row["otp_hash"], _hash_otp(otp)):
        execute("UPDATE otp_codes SET attempts=attempts+1 WHERE id=%s", (row["id"],))
        return fail("Incorrect OTP.", 400)
    execute("UPDATE otp_codes SET used=1 WHERE id=%s", (row["id"],))
    user = _find_user(identifier, "student")
    if not user or not user["is_active"]:
        return fail("Account not available.", 403)
    _start_session(user)
    return ok(redirect="/student/dashboard")


# ---------------- Tutor ----------------
@bp.post("/tutor/register")
def tutor_register():
    f = request.form
    name = clean_text(f.get("full_name"), 120)
    email = clean_text(f.get("email"), 150).lower()
    mobile = clean_mobile(f.get("mobile"))
    password = f.get("password") or ""
    if len(name) < 2:
        return fail("Please enter your full name.")
    if not valid_email(email):
        return fail("Please enter a valid email address.")
    if not mobile:
        return fail("Enter a valid 10-digit Indian mobile number.")
    if len(password) < 8:
        return fail("Password must be at least 8 characters.")
    if password != f.get("confirm_password"):
        return fail("Passwords do not match.")
    if query("SELECT id FROM users WHERE email=%s OR mobile=%s", (email, mobile), one=True):
        return fail("An account with this email or mobile already exists.", 409)
    try:
        profile = parse_profile(f)
        photo = save_photo(request.files.get("photo"))
    except ProfileError as exc:
        return fail(str(exc))
    try:
        with transaction() as cur:
            cur.execute("INSERT INTO users (role, full_name, email, mobile, password_hash) "
                        "VALUES ('tutor',%s,%s,%s,%s)", (name, email, mobile, generate_password_hash(password)))
            uid = cur.lastrowid
            write_profile(cur, uid, profile, photo, create=True)
    except pymysql.err.IntegrityError:
        return fail("An account with this email or mobile already exists.", 409)
    user = query("SELECT * FROM users WHERE id=%s", (uid,), one=True)
    _start_session(user)
    return ok(redirect="/tutor/dashboard")


def _password_login(role, redirect_to):
    d = request.get_json(silent=True) or {}
    identifier = clean_text(d.get("identifier"), 150)
    key = f"{role}:{identifier.lower()}"
    if _throttled(key):
        return fail("Too many attempts. Try again in a few minutes.", 429)
    user = _find_user(identifier, role)
    if not user or not user["password_hash"] or not check_password_hash(user["password_hash"], d.get("password") or ""):
        _note_attempt(key)
        return fail("Incorrect email/mobile or password.", 401)
    if not user["is_active"]:
        return fail("This account has been disabled. Contact the admin.", 403)
    _start_session(user)
    return ok(redirect=redirect_to)


@bp.post("/tutor/login")
def tutor_login():
    return _password_login("tutor", "/tutor/dashboard")


@bp.post("/admin/login")
def admin_login():
    return _password_login("admin", "/admin/dashboard")
