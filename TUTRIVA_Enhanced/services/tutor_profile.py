"""Validate and save a tutor's profile (used by registration AND profile editing)."""
import json
import os
import secrets

from flask import current_app
from werkzeug.utils import secure_filename

from utils import clean_text, minutes_between, parse_time, to_float, to_int

MODES = ("online", "offline", "both")


class ProfileError(ValueError):
    pass


def parse_profile(form):
    """Turn the submitted form into a validated dict. Raises ProfileError with a friendly message."""
    try:
        extra = json.loads(form.get("profile_json") or "{}")
    except json.JSONDecodeError:
        raise ProfileError("Invalid form data.")

    d = {
        "city": clean_text(form.get("city"), 80),
        "locality": clean_text(form.get("locality"), 120),
        "highest_qualification": clean_text(form.get("highest_qualification"), 120),
        "college": clean_text(form.get("college"), 150),
        "specialization": clean_text(form.get("specialization"), 150),
        "certifications": clean_text(form.get("certifications"), 500),
        "total_experience_years": to_float(form.get("total_experience_years"), -1),
        "previous_experience": clean_text(form.get("previous_experience"), 800),
        "intro": clean_text(form.get("intro"), 800),
        "teaching_approach": clean_text(form.get("teaching_approach"), 800),
        "teaching_mode": form.get("teaching_mode"),
        "individual_fee": to_float(form.get("individual_fee"), -1),
        "group_enabled": 1 if form.get("group_enabled") in ("1", "true", "on") else 0,
        "group_fee": to_float(form.get("group_fee"), 0),
        "max_group_capacity": to_int(form.get("max_group_capacity"), 0),
        "session_duration_minutes": to_int(form.get("session_duration_minutes"), 0),
    }
    for field, label in (("city", "City"), ("highest_qualification", "Highest qualification"),
                         ("college", "College/University")):
        if not d[field]:
            raise ProfileError(f"{label} is required.")
    if d["total_experience_years"] < 0 or d["total_experience_years"] > 60:
        raise ProfileError("Enter total teaching experience in years (0-60).")
    if d["teaching_mode"] not in MODES:
        raise ProfileError("Choose a teaching preference: online, offline or both.")
    if d["individual_fee"] <= 0 or d["individual_fee"] > 100000:
        raise ProfileError("Enter a valid individual session fee.")
    if not 15 <= d["session_duration_minutes"] <= 240:
        raise ProfileError("Session duration must be between 15 and 240 minutes.")
    if d["group_enabled"]:
        if d["group_fee"] <= 0:
            raise ProfileError("Enter the group session fee (per student).")
        if not 2 <= d["max_group_capacity"] <= 10:
            raise ProfileError("Maximum group capacity must be between 2 and 10.")
    else:
        d["group_fee"], d["max_group_capacity"] = 0, 4

    # subjects
    subjects = []
    for s in extra.get("subjects", []):
        name, level = clean_text(s.get("subject_name"), 80), clean_text(s.get("level"), 80)
        if not name and not level:
            continue
        if not name or not level:
            raise ProfileError("Each subject needs a name and a class/level.")
        subjects.append({"subject_name": name, "level": level,
                         "experience_years": max(0, to_float(s.get("experience_years"), 0)),
                         "description": clean_text(s.get("description"), 400)})
    if not subjects:
        raise ProfileError("Add at least one subject you teach.")
    d["subjects"] = subjects

    # locations (public teaching areas)
    locations = []
    for loc in extra.get("locations", []):
        area = clean_text(loc.get("area"), 120)
        lat, lng = to_float(loc.get("latitude")), to_float(loc.get("longitude"))
        if not area and lat is None:
            continue
        if not area or lat is None or lng is None or not (-90 <= lat <= 90 and -180 <= lng <= 180):
            raise ProfileError("Each teaching location needs an area name and a point on the map.")
        locations.append({"city": clean_text(loc.get("city"), 80) or d["city"], "area": area,
                          "label": clean_text(loc.get("label"), 150),
                          "latitude": lat, "longitude": lng,
                          "travel_radius_km": min(50, max(0, to_float(loc.get("travel_radius_km"), 3)))})
    if d["teaching_mode"] in ("offline", "both") and not locations:
        raise ProfileError("Offline tutors must add at least one public teaching area on the map.")
    d["locations"] = locations

    # availability
    slots = []
    for a in extra.get("availability", []):
        day = to_int(a.get("day_of_week"))
        try:
            st, en = a.get("start_time", ""), a.get("end_time", "")
            parse_time(st), parse_time(en)
            mins = minutes_between(st, en)
        except (ValueError, AttributeError):
            raise ProfileError("Availability times must look like 18:00.")
        if day is None or not 0 <= day <= 6:
            raise ProfileError("Invalid availability day.")
        if mins < 15:
            raise ProfileError("Each time slot must end after it starts (minimum 15 minutes).")
        slots.append({"day_of_week": day, "start_time": st[:5], "end_time": en[:5]})
    if not slots:
        raise ProfileError("Add at least one available day and time slot.")
    if len({(s["day_of_week"], s["start_time"]) for s in slots}) != len(slots):
        raise ProfileError("Duplicate availability slots found.")
    d["availability"] = slots
    return d


def save_photo(file_storage):
    """Save an uploaded image safely. Returns the stored filename or None."""
    if not file_storage or not file_storage.filename:
        return None
    ext = secure_filename(file_storage.filename).rsplit(".", 1)[-1].lower()
    if ext not in current_app.config["ALLOWED_IMAGE_EXT"]:
        raise ProfileError("Profile photo must be a PNG, JPG or WEBP image.")
    head = file_storage.stream.read(12)
    file_storage.stream.seek(0)
    if not (head.startswith(b"\x89PNG") or head[:3] == b"\xff\xd8\xff" or
            (head[:4] == b"RIFF" and head[8:12] == b"WEBP")):
        raise ProfileError("That file is not a valid image.")
    name = f"{secrets.token_hex(8)}.{ext}"
    file_storage.save(os.path.join(current_app.config["UPLOAD_FOLDER"], name))
    return name


def write_profile(cur, user_id, d, photo=None, create=False):
    """Insert/update tutors row and replace subjects, locations and availability.
    Old BOOKINGS are never touched: they keep their own fee/subject/time snapshot."""
    cols = ["city", "locality", "highest_qualification", "college", "specialization",
            "certifications", "total_experience_years", "previous_experience", "intro",
            "teaching_approach", "teaching_mode", "individual_fee", "group_enabled",
            "group_fee", "max_group_capacity", "session_duration_minutes"]
    vals = [d[c] for c in cols]
    if create:
        cur.execute(f"INSERT INTO tutors (user_id, photo, {', '.join(cols)}) "
                    f"VALUES (%s, %s, {', '.join(['%s'] * len(cols))})", [user_id, photo] + vals)
    else:
        sets = ", ".join(f"{c}=%s" for c in cols)
        if photo:
            sets += ", photo=%s"
            vals.append(photo)
        cur.execute(f"UPDATE tutors SET {sets} WHERE user_id=%s", vals + [user_id])
        for t in ("tutor_subjects", "tutor_locations", "tutor_availability"):
            cur.execute(f"DELETE FROM {t} WHERE tutor_id=%s", (user_id,))
    for s in d["subjects"]:
        cur.execute("INSERT INTO tutor_subjects (tutor_id, subject_name, level, experience_years, description) "
                    "VALUES (%s,%s,%s,%s,%s)",
                    (user_id, s["subject_name"], s["level"], s["experience_years"], s["description"]))
    for l in d["locations"]:
        cur.execute("INSERT INTO tutor_locations (tutor_id, city, area, label, latitude, longitude, travel_radius_km) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s)",
                    (user_id, l["city"], l["area"], l["label"], l["latitude"], l["longitude"], l["travel_radius_km"]))
    for a in d["availability"]:
        cur.execute("INSERT INTO tutor_availability (tutor_id, day_of_week, start_time, end_time) VALUES (%s,%s,%s,%s)",
                    (user_id, a["day_of_week"], a["start_time"], a["end_time"]))
