"""Authenticated notification inbox for all platform roles."""
from flask import Blueprint, request
from db import execute, query
from utils import login_required, ok, to_int, fail

bp = Blueprint("notifications", __name__, url_prefix="/api")

@bp.get("/notifications")
@login_required("student", "tutor", "admin")
def list_notifications():
    uid = request.user["id"]
    rows = query("SELECT id,title,message,link,is_read,created_at FROM notifications WHERE user_id=%s ORDER BY id DESC LIMIT 60", (uid,))
    unread = query("SELECT COUNT(*) n FROM notifications WHERE user_id=%s AND is_read=0", (uid,), one=True)["n"]
    return ok(notifications=rows, unread=unread)

@bp.post("/notifications/<int:nid>/read")
@login_required("student", "tutor", "admin")
def mark_read(nid):
    execute("UPDATE notifications SET is_read=1 WHERE id=%s AND user_id=%s", (nid, request.user["id"]))
    return ok(message="Notification marked as read.")

@bp.post("/notifications/read-all")
@login_required("student", "tutor", "admin")
def mark_all_read():
    execute("UPDATE notifications SET is_read=1 WHERE user_id=%s AND is_read=0", (request.user["id"],))
    return ok(message="All notifications marked as read.")
