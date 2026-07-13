from __future__ import annotations

import os
import sqlite3
import calendar
import math
from datetime import datetime
from functools import wraps
from pathlib import Path

from flask import (
    Flask, flash, g, redirect, render_template, request, session, url_for
)
from werkzeug.security import check_password_hash, generate_password_hash
import requests

BASE_DIR = Path(__file__).resolve().parent
DATABASE = BASE_DIR / "hit_sync.db"

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dev-change-this-secret")


def format_time_12h(value):
    """Convert stored HH:MM time into a readable 12-hour time."""
    if not value:
        return ""
    try:
        parsed = datetime.strptime(str(value)[:5], "%H:%M")
        # Remove the leading zero and use lowercase am/pm.
        return parsed.strftime("%I:%M %p").lstrip("0").lower()
    except (TypeError, ValueError):
        return value


app.jinja_env.filters["time12"] = format_time_12h


def ensure_column(db, table_name, column_name, definition):
    columns = {
        row["name"]
        for row in db.execute(f"PRAGMA table_info({table_name})").fetchall()
    }
    if column_name not in columns:
        db.execute(
            f"ALTER TABLE {table_name} ADD COLUMN {column_name} {definition}"
        )


def geocode_zip(zip_code):
    """Resolve a US ZIP code to approximate latitude/longitude."""
    if not zip_code:
        return None, None
    try:
        response = requests.get(
            f"https://api.zippopotam.us/us/{zip_code}",
            timeout=5,
        )
        response.raise_for_status()
        places = response.json().get("places", [])
        if not places:
            return None, None
        return float(places[0]["latitude"]), float(places[0]["longitude"])
    except (requests.RequestException, ValueError, KeyError, TypeError):
        return None, None


def haversine_miles(lat1, lon1, lat2, lon2):
    if None in (lat1, lon1, lat2, lon2):
        return None
    earth_radius_miles = 3958.8
    lat1, lon1, lat2, lon2 = map(
        math.radians, [lat1, lon1, lat2, lon2]
    )
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    a = (
        math.sin(dlat / 2) ** 2
        + math.cos(lat1)
        * math.cos(lat2)
        * math.sin(dlon / 2) ** 2
    )
    return earth_radius_miles * 2 * math.atan2(
        math.sqrt(a), math.sqrt(1 - a)
    )


def user_distance_miles(other_user):
    if g.get("user") is None:
        return None
    return haversine_miles(
        g.user["latitude"],
        g.user["longitude"],
        other_user["latitude"],
        other_user["longitude"],
    )


def get_db() -> sqlite3.Connection:
    if "db" not in g:
        g.db = sqlite3.connect(DATABASE)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(_error=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    db = get_db()
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            full_name TEXT NOT NULL,
            age INTEGER,
            gender TEXT,
            city TEXT,
            state TEXT,
            utr REAL,
            wtn REAL,
            handedness TEXT,
            preferred_surface TEXT,
            play_type TEXT,
            bio TEXT,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS availability (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            availability_type TEXT NOT NULL CHECK (availability_type IN ('weekly','daily')),
            weekday TEXT,
            specific_date TEXT,
            start_time TEXT NOT NULL,
            end_time TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS friendships (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            requester_id INTEGER NOT NULL,
            addressee_id INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending'
                CHECK (status IN ('pending','accepted','declined')),
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(requester_id, addressee_id),
            FOREIGN KEY (requester_id) REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY (addressee_id) REFERENCES users(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS groups (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            owner_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (owner_id) REFERENCES users(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS group_members (
            group_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            PRIMARY KEY (group_id, user_id),
            FOREIGN KEY (group_id) REFERENCES groups(id) ON DELETE CASCADE,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS practice_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sender_id INTEGER NOT NULL,
            recipient_id INTEGER NOT NULL,
            proposed_date TEXT NOT NULL,
            start_time TEXT NOT NULL,
            end_time TEXT NOT NULL,
            court TEXT,
            note TEXT,
            status TEXT NOT NULL DEFAULT 'pending'
                CHECK (status IN ('pending','accepted','declined','cancelled')),
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (sender_id) REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY (recipient_id) REFERENCES users(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sender_id INTEGER NOT NULL,
            recipient_id INTEGER NOT NULL,
            body TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (sender_id) REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY (recipient_id) REFERENCES users(id) ON DELETE CASCADE
        );
        

        CREATE TABLE IF NOT EXISTS group_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            group_id INTEGER NOT NULL,
            sender_id INTEGER NOT NULL,
            body TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (group_id) REFERENCES groups(id) ON DELETE CASCADE,
            FOREIGN KEY (sender_id) REFERENCES users(id) ON DELETE CASCADE
        );
        """
    )

    ensure_column(db, "users", "zip_code", "TEXT")
    ensure_column(db, "users", "latitude", "REAL")
    ensure_column(db, "users", "longitude", "REAL")
    ensure_column(db, "users", "paid_hits", "INTEGER NOT NULL DEFAULT 0")
    ensure_column(db, "users", "usta_rating", "TEXT")

    ensure_column(db, "practice_requests", "cancellation_reason", "TEXT")
    ensure_column(db, "practice_requests", "cancelled_by_id", "INTEGER")
    ensure_column(db, "practice_requests", "cancellation_notified_to", "INTEGER")
    ensure_column(db, "practice_requests", "cancellation_seen", "INTEGER NOT NULL DEFAULT 0")

    db.commit()


@app.before_request
def load_logged_in_user():
    user_id = session.get("user_id")
    g.user = None
    if user_id is not None:
        g.user = get_db().execute(
            "SELECT * FROM users WHERE id = ?", (user_id,)
        ).fetchone()


@app.context_processor
def inject_notifications():
    if g.get("user") is None:
        return {
            "notification_count": 0,
            "friend_notification_count": 0,
            "hit_notification_count": 0,
            "cancellation_notification_count": 0,
            "notification_items": [],
        }

    db = get_db()
    friend_rows = db.execute(
        """
        SELECT f.id, u.full_name
        FROM friendships f
        JOIN users u ON u.id = f.requester_id
        WHERE f.addressee_id = ? AND f.status = 'pending'
        ORDER BY f.created_at DESC
        LIMIT 5
        """,
        (g.user["id"],),
    ).fetchall()

    hit_rows = db.execute(
        """
        SELECT pr.id, pr.proposed_date, pr.start_time, u.full_name
        FROM practice_requests pr
        JOIN users u ON u.id = pr.sender_id
        WHERE pr.recipient_id = ? AND pr.status = 'pending'
        ORDER BY pr.created_at DESC
        LIMIT 5
        """,
        (g.user["id"],),
    ).fetchall()

    cancellation_rows = db.execute(
        """
        SELECT pr.id, pr.proposed_date, pr.cancellation_reason,
               u.full_name AS cancelled_by_name
        FROM practice_requests pr
        JOIN users u ON u.id = pr.cancelled_by_id
        WHERE pr.cancellation_notified_to = ?
          AND pr.cancellation_seen = 0
          AND pr.status = 'cancelled'
        ORDER BY pr.id DESC
        LIMIT 5
        """,
        (g.user["id"],),
    ).fetchall()

    items = []
    for row in friend_rows:
        items.append({
            "type": "friend",
            "text": f'{row["full_name"]} sent you a friend request.',
            "url": url_for("dashboard"),
        })
    for row in hit_rows:
        items.append({
            "type": "hit",
            "text": f'{row["full_name"]} requested a hit on {row["proposed_date"]} at {format_time_12h(row["start_time"])}.',
            "url": url_for("dashboard"),
        })
    for row in cancellation_rows:
        reason = row["cancellation_reason"] or "No reason provided."
        items.append({
            "type": "cancel",
            "text": f'{row["cancelled_by_name"]} cancelled the hit on {row["proposed_date"]}. Reason: {reason}',
            "url": url_for("acknowledge_cancellation", request_id=row["id"]),
        })

    return {
        "notification_count": len(friend_rows) + len(hit_rows) + len(cancellation_rows),
        "friend_notification_count": len(friend_rows),
        "hit_notification_count": len(hit_rows),
        "cancellation_notification_count": len(cancellation_rows),
        "notification_items": items,
    }


def login_required(view):
    @wraps(view)
    def wrapped_view(**kwargs):
        if g.user is None:
            flash("Please log in first.", "warning")
            return redirect(url_for("login"))
        return view(**kwargs)
    return wrapped_view


def accepted_friend_ids(user_id: int) -> set[int]:
    rows = get_db().execute(
        """
        SELECT CASE
            WHEN requester_id = ? THEN addressee_id
            ELSE requester_id
        END AS friend_id
        FROM friendships
        WHERE status = 'accepted'
          AND (requester_id = ? OR addressee_id = ?)
        """,
        (user_id, user_id, user_id),
    ).fetchall()
    return {row["friend_id"] for row in rows}


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/register", methods=("GET", "POST"))
def register():
    if request.method == "POST":
        username = request.form["username"].strip()
        email = request.form["email"].strip().lower()
        full_name = request.form["full_name"].strip()
        password = request.form["password"]

        error = None
        if not username or not email or not full_name or not password:
            error = "All fields are required."
        elif len(password) < 8:
            error = "Password must be at least 8 characters."

        if error is None:
            try:
                db = get_db()
                db.execute(
                    """
                    INSERT INTO users (username, email, password_hash, full_name)
                    VALUES (?, ?, ?, ?)
                    """,
                    (username, email, generate_password_hash(password, method="pbkdf2:sha256"), full_name),
                )
                db.commit()
                new_user = db.execute(
                    "SELECT * FROM users WHERE username = ?",
                    (username,),
                ).fetchone()
                session.clear()
                session["user_id"] = new_user["id"]
                flash("Account created. Complete your player profile to get started.", "success")
                return redirect(url_for("profile", setup="1"))
            except sqlite3.IntegrityError:
                error = "That username or email is already in use."

        flash(error, "danger")
    return render_template("register.html")


@app.route("/login", methods=("GET", "POST"))
def login():
    if request.method == "POST":
        identifier = request.form["identifier"].strip()
        password = request.form["password"]
        user = get_db().execute(
            "SELECT * FROM users WHERE username = ? OR email = ?",
            (identifier, identifier.lower()),
        ).fetchone()

        if user is None or not check_password_hash(user["password_hash"], password):
            flash("Invalid username/email or password.", "danger")
        else:
            session.clear()
            session["user_id"] = user["id"]
            flash("Welcome back!", "success")
            return redirect(url_for("dashboard"))
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "success")
    return redirect(url_for("index"))


@app.route("/dashboard")
@login_required
def dashboard():
    db = get_db()
    upcoming = db.execute(
        """
        SELECT pr.*, u.full_name AS other_name
        FROM practice_requests pr
        JOIN users u ON u.id =
            CASE WHEN pr.sender_id = ? THEN pr.recipient_id ELSE pr.sender_id END
        WHERE (pr.sender_id = ? OR pr.recipient_id = ?)
          AND pr.status IN ('pending','accepted')
          AND pr.proposed_date >= date('now')
        ORDER BY pr.proposed_date, pr.start_time
        LIMIT 8
        """,
        (g.user["id"], g.user["id"], g.user["id"]),
    ).fetchall()

    availability = db.execute(
        """
        SELECT * FROM availability
        WHERE user_id = ?
        ORDER BY availability_type, specific_date, weekday, start_time
        """,
        (g.user["id"],),
    ).fetchall()

    pending_friends = db.execute(
        """
        SELECT f.id AS request_id, u.*
        FROM friendships f
        JOIN users u ON u.id = f.requester_id
        WHERE f.addressee_id = ? AND f.status = 'pending'
        """,
        (g.user["id"],),
    ).fetchall()

    return render_template(
        "dashboard.html",
        upcoming=upcoming,
        availability=availability,
        pending_friends=pending_friends,
    )


@app.route("/profile", methods=("GET", "POST"))
@login_required
def profile():
    first_setup = request.args.get("setup") == "1"

    if request.method == "POST":
        form = request.form
        try:
            age = int(form["age"]) if form.get("age") else None
            utr = float(form["utr"]) if form.get("utr") else None
            wtn = float(form["wtn"]) if form.get("wtn") else None
        except ValueError:
            flash("Age, UTR, and WTN must be valid numbers.", "danger")
            return redirect(url_for("profile", setup="1" if first_setup else None))

        zip_code = form.get("zip_code", "").strip()
        latitude = g.user["latitude"]
        longitude = g.user["longitude"]
        if zip_code and zip_code != (g.user["zip_code"] or ""):
            resolved_lat, resolved_lon = geocode_zip(zip_code)
            if resolved_lat is not None:
                latitude, longitude = resolved_lat, resolved_lon
            else:
                flash(
                    "Your profile was saved, but the ZIP code could not be located.",
                    "warning",
                )

        get_db().execute(
            """
            UPDATE users SET
                full_name=?, age=?, gender=?, city=?, state=?,
                zip_code=?, latitude=?, longitude=?,
                utr=?, wtn=?, usta_rating=?, paid_hits=?,
                handedness=?, preferred_surface=?, play_type=?, bio=?
            WHERE id=?
            """,
            (
                form["full_name"].strip(),
                age,
                form.get("gender", ""),
                form.get("city", "").strip(),
                form.get("state", "").strip(),
                zip_code,
                latitude,
                longitude,
                utr,
                wtn,
                form.get("usta_rating", "").strip(),
                1 if form.get("paid_hits") == "1" else 0,
                form.get("handedness", ""),
                form.get("preferred_surface", ""),
                form.get("play_type", ""),
                form.get("bio", "").strip(),
                g.user["id"],
            ),
        )
        get_db().commit()
        flash("Profile updated.", "success")

        if first_setup:
            return redirect(url_for("dashboard"))
        return redirect(url_for("profile"))

    return render_template("profile.html", first_setup=first_setup)


@app.route("/availability/add", methods=("POST",))
@login_required
def add_availability():
    availability_type = request.form["availability_type"]
    start_time = request.form["start_time"]
    end_time = request.form["end_time"]
    weekday = request.form.get("weekday") or None
    specific_date = request.form.get("specific_date") or None

    if not start_time or not end_time or start_time >= end_time:
        flash("Enter a valid start and end time.", "danger")
        return redirect(url_for("dashboard"))

    if availability_type == "weekly" and not weekday:
        flash("Choose a weekday for recurring availability.", "danger")
        return redirect(url_for("dashboard"))
    if availability_type == "daily" and not specific_date:
        flash("Choose a date for one-time availability.", "danger")
        return redirect(url_for("dashboard"))

    get_db().execute(
        """
        INSERT INTO availability
        (user_id, availability_type, weekday, specific_date, start_time, end_time)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (g.user["id"], availability_type, weekday, specific_date, start_time, end_time),
    )
    get_db().commit()
    flash("Availability added.", "success")
    return redirect(url_for("dashboard"))


@app.route("/availability/<int:availability_id>/delete", methods=("POST",))
@login_required
def delete_availability(availability_id):
    get_db().execute(
        "DELETE FROM availability WHERE id = ? AND user_id = ?",
        (availability_id, g.user["id"]),
    )
    get_db().commit()
    flash("Availability removed.", "success")
    return redirect(url_for("dashboard"))



def parse_time_to_minutes(value: str) -> int:
    hours, minutes = map(int, value.split(":"))
    return hours * 60 + minutes


def overlap_window(start_a: str, end_a: str, start_b: str, end_b: str):
    start = max(parse_time_to_minutes(start_a), parse_time_to_minutes(start_b))
    end = min(parse_time_to_minutes(end_a), parse_time_to_minutes(end_b))
    if start >= end:
        return None

    def fmt(total_minutes: int) -> str:
        hours = total_minutes // 60
        minutes = total_minutes % 60
        suffix = "AM" if hours < 12 else "PM"
        return f"{hours % 12 or 12}:{minutes:02d} {suffix}"

    return f"{fmt(start)}–{fmt(end)}"


def get_schedule_overlaps(current_user_id: int, other_user_id: int):
    db = get_db()
    mine = db.execute("SELECT * FROM availability WHERE user_id = ?", (current_user_id,)).fetchall()
    theirs = db.execute("SELECT * FROM availability WHERE user_id = ?", (other_user_id,)).fetchall()
    overlaps = []

    for my_slot in mine:
        for their_slot in theirs:
            same_day = False
            label = None

            if my_slot["availability_type"] == "weekly" and their_slot["availability_type"] == "weekly":
                same_day = my_slot["weekday"] == their_slot["weekday"]
                label = my_slot["weekday"]
            elif my_slot["availability_type"] == "daily" and their_slot["availability_type"] == "daily":
                same_day = my_slot["specific_date"] == their_slot["specific_date"]
                label = my_slot["specific_date"]
            elif my_slot["availability_type"] == "daily" and their_slot["availability_type"] == "weekly":
                try:
                    same_day = datetime.strptime(my_slot["specific_date"], "%Y-%m-%d").strftime("%A") == their_slot["weekday"]
                    label = my_slot["specific_date"]
                except (TypeError, ValueError):
                    pass
            elif my_slot["availability_type"] == "weekly" and their_slot["availability_type"] == "daily":
                try:
                    same_day = datetime.strptime(their_slot["specific_date"], "%Y-%m-%d").strftime("%A") == my_slot["weekday"]
                    label = their_slot["specific_date"]
                except (TypeError, ValueError):
                    pass

            if same_day:
                window = overlap_window(my_slot["start_time"], my_slot["end_time"], their_slot["start_time"], their_slot["end_time"])
                if window:
                    overlaps.append(f"{label}: {window}")

    return sorted(set(overlaps))


def player_filter_query(form):
    conditions = ["u.id != ?"]
    params = [g.user["id"]]

    if form.get("search"):
        conditions.append(
            "(LOWER(u.full_name) LIKE LOWER(?) OR LOWER(u.username) LIKE LOWER(?))"
        )
        search_term = f"%{form['search'].strip()}%"
        params.extend([search_term, search_term])

    if form.get("city"):
        conditions.append("LOWER(TRIM(u.city)) = LOWER(TRIM(?))")
        params.append(form["city"])
    if form.get("gender"):
        conditions.append("u.gender = ?")
        params.append(form["gender"])
    if form.get("min_age"):
        conditions.append("u.age >= ?")
        params.append(int(form["min_age"]))
    if form.get("max_age"):
        conditions.append("u.age <= ?")
        params.append(int(form["max_age"]))
    if form.get("min_utr"):
        conditions.append("u.utr >= ?")
        params.append(float(form["min_utr"]))
    if form.get("max_utr"):
        conditions.append("u.utr <= ?")
        params.append(float(form["max_utr"]))
    if form.get("surface"):
        conditions.append("u.preferred_surface = ?")
        params.append(form["surface"])
    if form.get("handedness"):
        conditions.append("u.handedness = ?")
        params.append(form["handedness"])
    if form.get("play_type"):
        conditions.append("u.play_type = ?")
        params.append(form["play_type"])
    if form.get("paid_hits") == "1":
        conditions.append("u.paid_hits = 1")
    if form.get("usta_rating"):
        conditions.append("u.usta_rating = ?")
        params.append(form["usta_rating"])

    return conditions, params


def friendship_status_sets():
    friend_ids = accepted_friend_ids(g.user["id"])
    pending_rows = get_db().execute(
        """SELECT requester_id, addressee_id FROM friendships
           WHERE status = 'pending' AND (requester_id = ? OR addressee_id = ?)""",
        (g.user["id"], g.user["id"]),
    ).fetchall()
    pending_ids = {
        row["addressee_id"] if row["requester_id"] == g.user["id"] else row["requester_id"]
        for row in pending_rows
    }
    return friend_ids, pending_ids


@app.route("/players")
@login_required
def players():
    conditions, params = player_filter_query(request.args)
    base_rows = get_db().execute(
        f"""
        SELECT u.*,
               CASE WHEN u.utr IS NULL OR ? IS NULL THEN 999
                    ELSE ABS(u.utr - ?) END AS utr_difference
        FROM users u
        WHERE {' AND '.join(conditions)}
        ORDER BY utr_difference, u.full_name
        LIMIT 200
        """,
        [g.user["utr"], g.user["utr"], *params],
    ).fetchall()

    max_distance = request.args.get("max_distance", type=float)
    rows = []
    for row in base_rows:
        overlaps = get_schedule_overlaps(g.user["id"], row["id"])
        if not overlaps:
            continue

        distance = user_distance_miles(row)
        if max_distance is not None and (distance is None or distance > max_distance):
            continue

        player = dict(row)
        player["overlaps"] = overlaps
        player["distance_miles"] = distance
        rows.append(player)

    friend_ids, pending_ids = friendship_status_sets()
    return render_template(
        "players.html",
        players=rows,
        friend_ids=friend_ids,
        pending_ids=pending_ids,
    )


@app.route("/find-friends")
@login_required
def find_friends():
    conditions, params = player_filter_query(request.args)
    base_rows = get_db().execute(
        f"""
        SELECT u.*,
               CASE WHEN u.utr IS NULL OR ? IS NULL THEN 999
                    ELSE ABS(u.utr - ?) END AS utr_difference
        FROM users u
        WHERE {' AND '.join(conditions)}
        ORDER BY utr_difference, u.full_name
        LIMIT 200
        """,
        [g.user["utr"], g.user["utr"], *params],
    ).fetchall()

    max_distance = request.args.get("max_distance", type=float)
    rows = []
    for row in base_rows:
        distance = user_distance_miles(row)
        if max_distance is not None and (distance is None or distance > max_distance):
            continue
        player = dict(row)
        player["distance_miles"] = distance
        rows.append(player)

    friend_ids, pending_ids = friendship_status_sets()
    return render_template(
        "find_friends.html",
        players=rows,
        friend_ids=friend_ids,
        pending_ids=pending_ids,
    )


@app.route("/player/<int:user_id>/schedule")
@login_required
def player_schedule(user_id):
    player = get_db().execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    if not player:
        flash("Player not found.", "danger")
        return redirect(url_for("players"))

    schedule = get_db().execute(
        """SELECT * FROM availability
           WHERE user_id = ?
           ORDER BY CASE availability_type WHEN 'weekly' THEN 0 ELSE 1 END,
                    weekday, specific_date, start_time""",
        (user_id,),
    ).fetchall()
    overlaps = get_schedule_overlaps(g.user["id"], user_id)
    return render_template("player_schedule.html", player=player, schedule=schedule, overlaps=overlaps)




@app.route("/courts")
@login_required
def courts():
    return render_template(
        "courts.html",
        return_user_id=request.args.get("user_id", type=int),
    )


@app.route("/calendar")
@login_required
def hit_calendar():
    today = datetime.now()
    try:
        year = int(request.args.get("year", today.year))
        month = int(request.args.get("month", today.month))
        if not 1 <= month <= 12:
            raise ValueError
    except ValueError:
        year, month = today.year, today.month

    db = get_db()
    accepted_hits = db.execute(
        """
        SELECT pr.*, u.full_name AS other_name
        FROM practice_requests pr
        JOIN users u ON u.id =
            CASE WHEN pr.sender_id = ? THEN pr.recipient_id ELSE pr.sender_id END
        WHERE (pr.sender_id = ? OR pr.recipient_id = ?)
          AND pr.status = 'accepted'
          AND strftime('%Y', pr.proposed_date) = ?
          AND strftime('%m', pr.proposed_date) = ?
        ORDER BY pr.proposed_date, pr.start_time
        """,
        (
            g.user["id"],
            g.user["id"],
            g.user["id"],
            f"{year:04d}",
            f"{month:02d}",
        ),
    ).fetchall()

    hits_by_day = {}
    for hit in accepted_hits:
        day = int(hit["proposed_date"][-2:])
        hits_by_day.setdefault(day, []).append(hit)

    month_weeks = calendar.Calendar(firstweekday=0).monthdayscalendar(year, month)

    if month == 1:
        previous_year, previous_month = year - 1, 12
    else:
        previous_year, previous_month = year, month - 1

    if month == 12:
        next_year, next_month = year + 1, 1
    else:
        next_year, next_month = year, month + 1

    return render_template(
        "calendar.html",
        year=year,
        month=month,
        month_name=calendar.month_name[month],
        month_weeks=month_weeks,
        hits_by_day=hits_by_day,
        previous_year=previous_year,
        previous_month=previous_month,
        next_year=next_year,
        next_month=next_month,
        today=today.date(),
    )


@app.route("/friend/request/<int:user_id>", methods=("POST",))
@login_required
def friend_request(user_id):
    if user_id == g.user["id"]:
        flash("You cannot friend yourself.", "danger")
        return redirect(url_for("players"))

    db = get_db()
    existing = db.execute(
        """
        SELECT * FROM friendships
        WHERE (requester_id=? AND addressee_id=?)
           OR (requester_id=? AND addressee_id=?)
        """,
        (g.user["id"], user_id, user_id, g.user["id"]),
    ).fetchone()

    if existing:
        flash("A friendship or request already exists.", "warning")
    else:
        db.execute(
            "INSERT INTO friendships (requester_id, addressee_id) VALUES (?, ?)",
            (g.user["id"], user_id),
        )
        db.commit()
        flash("Friend request sent.", "success")
    return redirect(request.referrer or url_for("players"))


@app.route("/friend/respond/<int:request_id>/<action>", methods=("POST",))
@login_required
def friend_respond(request_id, action):
    if action not in {"accepted", "declined"}:
        flash("Invalid action.", "danger")
        return redirect(url_for("dashboard"))
    get_db().execute(
        """
        UPDATE friendships SET status=?
        WHERE id=? AND addressee_id=? AND status='pending'
        """,
        (action, request_id, g.user["id"]),
    )
    get_db().commit()
    flash(f"Friend request {action}.", "success")
    return redirect(url_for("dashboard"))


@app.route("/friends")
@login_required
def friends():
    friend_ids = accepted_friend_ids(g.user["id"])
    friends_list = []
    if friend_ids:
        placeholders = ",".join("?" for _ in friend_ids)
        rows = get_db().execute(
            f"SELECT * FROM users WHERE id IN ({placeholders}) ORDER BY full_name",
            tuple(friend_ids),
        ).fetchall()
        for row in rows:
            friend = dict(row)
            friend["distance_miles"] = user_distance_miles(row)
            friends_list.append(friend)

    groups = get_db().execute(
        """
        SELECT DISTINCT gr.*
        FROM groups gr
        JOIN group_members gm ON gm.group_id = gr.id
        WHERE gm.user_id = ?
        ORDER BY gr.name
        """,
        (g.user["id"],),
    ).fetchall()

    return render_template(
        "friends.html",
        friends=friends_list,
        groups=groups,
    )


@app.route("/groups/create", methods=("POST",))
@login_required
def create_group():
    name = request.form["name"].strip()
    if not name:
        flash("Group name is required.", "danger")
    else:
        db = get_db()
        cursor = db.execute(
            "INSERT INTO groups (owner_id, name) VALUES (?, ?)", (g.user["id"], name)
        )
        db.execute(
            "INSERT INTO group_members (group_id, user_id) VALUES (?, ?)",
            (cursor.lastrowid, g.user["id"]),
        )
        db.commit()
        flash("Group created.", "success")
    return redirect(url_for("friends"))


@app.route("/groups/<int:group_id>")
@login_required
def group_detail(group_id):
    db = get_db()
    group = db.execute(
        """
        SELECT gr.*
        FROM groups gr
        JOIN group_members gm ON gm.group_id = gr.id
        WHERE gr.id = ? AND gm.user_id = ?
        """,
        (group_id, g.user["id"]),
    ).fetchone()

    if not group:
        flash("Group not found or you are not a member.", "danger")
        return redirect(url_for("friends"))

    members = db.execute(
        """
        SELECT u.* FROM group_members gm
        JOIN users u ON u.id = gm.user_id
        WHERE gm.group_id = ?
        ORDER BY u.full_name
        """,
        (group_id,),
    ).fetchall()

    available_friends = []
    if group["owner_id"] == g.user["id"]:
        friend_ids = accepted_friend_ids(g.user["id"])
        if friend_ids:
            placeholders = ",".join("?" for _ in friend_ids)
            available_friends = db.execute(
                f"""
                SELECT * FROM users
                WHERE id IN ({placeholders})
                  AND id NOT IN (
                      SELECT user_id FROM group_members WHERE group_id=?
                  )
                ORDER BY full_name
                """,
                (*friend_ids, group_id),
            ).fetchall()

    group_chat = db.execute(
        """
        SELECT gm.*, u.full_name AS sender_name
        FROM group_messages gm
        JOIN users u ON u.id = gm.sender_id
        WHERE gm.group_id = ?
        ORDER BY gm.created_at
        LIMIT 200
        """,
        (group_id,),
    ).fetchall()

    return render_template(
        "group_detail.html",
        group=group,
        members=members,
        available_friends=available_friends,
        group_chat=group_chat,
        is_owner=group["owner_id"] == g.user["id"],
    )



@app.route("/groups/<int:group_id>/rename", methods=("POST",))
@login_required
def rename_group(group_id):
    new_name = request.form.get("name", "").strip()
    group = get_db().execute(
        "SELECT * FROM groups WHERE id=? AND owner_id=?",
        (group_id, g.user["id"]),
    ).fetchone()
    if not group:
        flash("Only the group owner can rename this group.", "danger")
    elif not new_name:
        flash("Group name cannot be empty.", "danger")
    else:
        get_db().execute(
            "UPDATE groups SET name=? WHERE id=?",
            (new_name, group_id),
        )
        get_db().commit()
        flash("Group name updated.", "success")
    return redirect(url_for("group_detail", group_id=group_id))


@app.route("/groups/<int:group_id>/message", methods=("POST",))
@login_required
def send_group_message(group_id):
    membership = get_db().execute(
        "SELECT 1 FROM group_members WHERE group_id=? AND user_id=?",
        (group_id, g.user["id"]),
    ).fetchone()
    body = request.form.get("body", "").strip()
    if not membership:
        flash("You are not a member of this group.", "danger")
    elif body:
        get_db().execute(
            """
            INSERT INTO group_messages (group_id, sender_id, body)
            VALUES (?, ?, ?)
            """,
            (group_id, g.user["id"], body),
        )
        get_db().commit()
    return redirect(url_for("group_detail", group_id=group_id))


@app.route("/groups/<int:group_id>/invite-hit", methods=("POST",))
@login_required
def invite_group_hit(group_id):
    db = get_db()
    membership = db.execute(
        "SELECT 1 FROM group_members WHERE group_id=? AND user_id=?",
        (group_id, g.user["id"]),
    ).fetchone()
    if not membership:
        flash("You are not a member of this group.", "danger")
        return redirect(url_for("friends"))

    proposed_date = request.form.get("proposed_date", "")
    start_time = request.form.get("start_time", "")
    end_time = request.form.get("end_time", "")
    court = request.form.get("court", "").strip()
    note = request.form.get("note", "").strip()

    if not proposed_date or not start_time or not end_time or start_time >= end_time:
        flash("Enter a valid date and time for the group hit.", "danger")
        return redirect(url_for("group_detail", group_id=group_id))

    recipients = db.execute(
        """
        SELECT user_id FROM group_members
        WHERE group_id=? AND user_id != ?
        """,
        (group_id, g.user["id"]),
    ).fetchall()

    for recipient in recipients:
        db.execute(
            """
            INSERT INTO practice_requests
            (sender_id, recipient_id, proposed_date, start_time,
             end_time, court, note)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                g.user["id"],
                recipient["user_id"],
                proposed_date,
                start_time,
                end_time,
                court,
                f"[Group invite] {note}".strip(),
            ),
        )

    db.commit()
    flash(
        f"Hit invitation sent to {len(recipients)} group member(s).",
        "success",
    )
    return redirect(url_for("group_detail", group_id=group_id))


@app.route("/groups/<int:group_id>/add", methods=("POST",))
@login_required
def add_group_member(group_id):
    user_id = int(request.form["user_id"])
    group = get_db().execute(
        "SELECT * FROM groups WHERE id=? AND owner_id=?", (group_id, g.user["id"])
    ).fetchone()
    if group and user_id in accepted_friend_ids(g.user["id"]):
        get_db().execute(
            "INSERT OR IGNORE INTO group_members (group_id, user_id) VALUES (?, ?)",
            (group_id, user_id),
        )
        get_db().commit()
        flash("Friend added to group.", "success")
    return redirect(url_for("group_detail", group_id=group_id))


@app.route("/practice/request/<int:user_id>", methods=("GET", "POST"))
@login_required
def practice_request(user_id):
    other = get_db().execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
    if not other:
        flash("Player not found.", "danger")
        return redirect(url_for("players"))

    if request.method == "POST":
        proposed_date = request.form["proposed_date"]
        start_time = request.form["start_time"]
        end_time = request.form["end_time"]
        if not proposed_date or not start_time or not end_time or start_time >= end_time:
            flash("Enter a valid date and time.", "danger")
        else:
            get_db().execute(
                """
                INSERT INTO practice_requests
                (sender_id, recipient_id, proposed_date, start_time, end_time, court, note)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    g.user["id"], user_id, proposed_date, start_time, end_time,
                    request.form["court"].strip(),
                    request.form["note"].strip(),
                ),
            )
            get_db().commit()
            flash("Practice request sent.", "success")
            return redirect(url_for("dashboard"))
    return render_template(
        "practice_request.html",
        other=other,
        suggested_court=request.args.get("court", ""),
        draft_date=request.args.get("date", ""),
        draft_start=request.args.get("start", ""),
        draft_end=request.args.get("end", ""),
        draft_note=request.args.get("note", ""),
    )



@app.route("/practice/<int:request_id>/cancel", methods=("GET", "POST"))
@login_required
def cancel_hit(request_id):
    db = get_db()
    hit = db.execute(
        """
        SELECT pr.*,
               CASE WHEN pr.sender_id=? THEN recipient.full_name
                    ELSE sender.full_name END AS other_name
        FROM practice_requests pr
        JOIN users sender ON sender.id = pr.sender_id
        JOIN users recipient ON recipient.id = pr.recipient_id
        WHERE pr.id=?
        """,
        (g.user["id"], request_id),
    ).fetchone()

    if not hit or g.user["id"] not in {hit["sender_id"], hit["recipient_id"]}:
        flash("Hit not found.", "danger")
        return redirect(url_for("dashboard"))

    if hit["status"] not in {"pending", "accepted"}:
        flash("This hit can no longer be cancelled.", "warning")
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        reason = request.form.get("reason", "").strip()
        if not reason:
            flash("Please provide a reason for cancelling.", "danger")
            return render_template("cancel_hit.html", hit=hit)

        other_user_id = (
            hit["recipient_id"]
            if g.user["id"] == hit["sender_id"]
            else hit["sender_id"]
        )

        db.execute(
            """
            UPDATE practice_requests
            SET status='cancelled',
                cancellation_reason=?,
                cancelled_by_id=?,
                cancellation_notified_to=?,
                cancellation_seen=0
            WHERE id=?
            """,
            (reason, g.user["id"], other_user_id, request_id),
        )
        db.commit()
        flash("The hit was cancelled and the other player was notified.", "success")
        return redirect(url_for("dashboard"))

    return render_template("cancel_hit.html", hit=hit)


@app.route("/practice/cancellation/<int:request_id>/ack")
@login_required
def acknowledge_cancellation(request_id):
    get_db().execute(
        """
        UPDATE practice_requests
        SET cancellation_seen=1
        WHERE id=? AND cancellation_notified_to=?
        """,
        (request_id, g.user["id"]),
    )
    get_db().commit()
    return redirect(url_for("dashboard"))


@app.route("/practice/respond/<int:request_id>/<action>", methods=("POST",))
@login_required
def practice_respond(request_id, action):
    if action not in {"accepted", "declined"}:
        flash("Invalid action.", "danger")
        return redirect(url_for("dashboard"))

    db = get_db()
    row = db.execute(
        "SELECT * FROM practice_requests WHERE id=?",
        (request_id,),
    ).fetchone()

    if not row:
        flash("Request not found.", "danger")
    elif row["recipient_id"] != g.user["id"] or row["status"] != "pending":
        flash("You cannot respond to this request.", "danger")
    else:
        db.execute(
            "UPDATE practice_requests SET status=? WHERE id=?",
            (action, request_id),
        )
        db.commit()
        flash(f"Practice request {action}.", "success")

    return redirect(request.referrer or url_for("dashboard"))


@app.route("/messages")
@login_required
def messages():
    friend_ids = accepted_friend_ids(g.user["id"])
    friends_list = []
    if friend_ids:
        placeholders = ",".join("?" for _ in friend_ids)
        friends_list = get_db().execute(
            f"SELECT * FROM users WHERE id IN ({placeholders}) ORDER BY full_name",
            tuple(friend_ids),
        ).fetchall()
    return render_template("messages.html", friends=friends_list)


@app.route("/messages/<int:user_id>", methods=("GET", "POST"))
@login_required
def conversation(user_id):
    if user_id not in accepted_friend_ids(g.user["id"]):
        flash("You can only message accepted friends.", "warning")
        return redirect(url_for("messages"))

    other = get_db().execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
    if request.method == "POST":
        body = request.form["body"].strip()
        if body:
            get_db().execute(
                "INSERT INTO messages (sender_id, recipient_id, body) VALUES (?, ?, ?)",
                (g.user["id"], user_id, body),
            )
            get_db().commit()
        return redirect(url_for("conversation", user_id=user_id))

    chat = get_db().execute(
        """
        SELECT m.*, u.full_name AS sender_name
        FROM messages m
        JOIN users u ON u.id = m.sender_id
        WHERE (m.sender_id=? AND m.recipient_id=?)
           OR (m.sender_id=? AND m.recipient_id=?)
        ORDER BY m.created_at
        """,
        (g.user["id"], user_id, user_id, g.user["id"]),
    ).fetchall()
    return render_template("conversation.html", other=other, chat=chat)


@app.cli.command("init-db")
def init_db_command():
    init_db()
    print("Database initialized.")


with app.app_context():
    init_db()


if __name__ == "__main__":
    app.run(debug=True)
