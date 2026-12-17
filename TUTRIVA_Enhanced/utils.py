"""Shared helpers: JSON encoding, validation, login/role protection, activity log."""
import re
import secrets
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from functools import wraps

from flask import jsonify, redirect, request, session, url_for
from flask.json.provider import DefaultJSONProvider

from db import execute, query


# ---------- JSON: make MySQL types (Decimal, date, TIME) JSON friendly ----------
class TutrivaJSON(DefaultJSONProvider):
    @staticmethod
    def default(o):
        if isinstance(o, Decimal):
            return float(o)
        if isinstance(o, datetime):
            return o.strftime("%Y-%m-%d %H:%M:%S")
        if isinstance(o, date):
            return o.isoformat()
        if isinstance(o, timedelta):           # PyMySQL returns TIME columns as timedelta
            return fmt_time(o)
        if isinstance(o, time):
            return o.strftime("%H:%M")
        return DefaultJSONProvider.default(o)


def fmt_time(t):
    """timedelta/time -> 'HH:MM' (24h)."""
    if isinstance(t, timedelta):
        secs = int(t.total_seconds())
        return f"{secs // 3600:02d}:{(secs % 3600) // 60:02d}"
    if isinstance(t, time):
        return t.strftime("%H:%M")
    return str(t)[:5]


def parse_time(s):
    """'HH:MM' -> datetime.time (raises ValueError on bad input)."""
    return datetime.strptime(s.strip()[:5], "%H:%M").time()


def minutes_between(start, end):
    a, b = parse_time(start), parse_time(end)
    return (b.hour * 60 + b.minute) - (a.hour * 60 + a.minute)


# ---------- responses ----------
def ok(**data):
    return jsonify({"ok": True, **data})


def fail(message, status=400, **extra):
    return jsonify({"ok": False, "error": message, **extra}), status


# ---------- validation ----------
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def valid_email(v):
    return bool(v) and len(v) <= 150 and EMAIL_RE.match(v) is not None


def clean_mobile(v):
    """Keep digits only; accept 10 digits (optionally prefixed by 91/+91)."""
    digits = re.sub(r"\D", "", v or "")
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    return digits if re.fullmatch(r"[6-9]\d{9}", digits) else None


def clean_text(v, max_len=200):
    return (v or "").strip()[:max_len]


def to_float(v, default=None):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def to_int(v, default=None):
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


# ---------- authentication / authorisation ----------
def current_user():
    uid = session.get("user_id")
    if not uid:
        return None
    return query("SELECT id, role, full_name, email, mobile, is_active FROM users WHERE id=%s",
                 (uid,), one=True)


def login_required(*roles):
    """Protect a route. Usage: @login_required('student')  -> only students allowed.
    API routes (/api/...) get a JSON 401/403; page routes get redirected to the home page."""
    def deco(fn):
        @wraps(fn)
        def wrapper(*a, **kw):
            user = current_user()
            is_api = request.path.startswith("/api/")
            if not user or not user["is_active"]:
                session.clear()
                if is_api:
                    return fail("Please log in first.", 401)
                return redirect(url_for("pages.index", login="1"))
            if roles and user["role"] not in roles:
                if is_api:
                    return fail("You are not allowed to do this.", 403)
                return redirect(url_for("pages.index"))
            request.user = user
            return fn(*a, **kw)
        return wrapper
    return deco


def log_activity(user_id, action, details=None):
    execute("INSERT INTO activity_log (user_id, action, details) VALUES (%s,%s,%s)",
            (user_id, action, (details or "")[:300]))


def make_reference(prefix):
    return f"{prefix}-{secrets.token_hex(4).upper()}"


def money(v):
    return round(float(v or 0), 2)
