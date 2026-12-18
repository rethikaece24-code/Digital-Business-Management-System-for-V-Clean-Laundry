from flask import (
    Flask, render_template, request, redirect,
    url_for, flash, session, jsonify, send_from_directory
)
import sqlite3
import qrcode
from pathlib import Path
from datetime import datetime, timedelta
from functools import wraps

app = Flask(__name__)
app.secret_key = "v-clean-laundry-demo-secret-key"

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "database.db"
QR_DIR = BASE_DIR / "static" / "qrcodes"
QR_DIR.mkdir(parents=True, exist_ok=True)

STAGES = [
    "Receiving",
    "Sorting",
    "Washing",
    "Drying",
    "Ironing",
    "Packing",
    "Ready for Delivery",
    "Delivered"
]

WORKER_STATUSES = [
    "Available",
    "Busy",
    "Absent",
    "On Leave"
]

DELIVERY_STATUSES = [
    "Pending",
    "Picked Up",
    "Out for Delivery",
    "Delivered"
]


# =====================================================
# DATABASE FUNCTIONS
# =====================================================

def get_database():
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def column_exists(db, table, column):
    columns = db.execute(
        f"PRAGMA table_info({table})"
    ).fetchall()

    return any(row["name"] == column for row in columns)


def add_column_if_missing(db, table, column, definition):
    if not column_exists(db, table, column):
        db.execute(
            f"ALTER TABLE {table} ADD COLUMN {column} {definition}"
        )


def current_time():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def create_database():

    db = get_database()

    # GARMENTS
    db.execute("""
        CREATE TABLE IF NOT EXISTS garments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            customer TEXT NOT NULL,
            garment TEXT NOT NULL,
            stage TEXT NOT NULL,
            date_registered TEXT NOT NULL
        )
    """)

    # WORKERS
    db.execute("""
        CREATE TABLE IF NOT EXISTS workers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            phone TEXT,
            skills TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'Available'
        )
    """)

    # STAGE HISTORY
    db.execute("""
        CREATE TABLE IF NOT EXISTS stage_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            garment_id INTEGER NOT NULL,
            stage TEXT NOT NULL,
            changed_at TEXT NOT NULL
        )
    """)

    # DELIVERIES
    db.execute("""
        CREATE TABLE IF NOT EXISTS deliveries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            garment_id INTEGER NOT NULL,
            customer TEXT NOT NULL,
            address TEXT,
            delivery_person_id INTEGER,
            status TEXT NOT NULL DEFAULT 'Pending',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
    """)

    # NOTIFICATIONS
    db.execute("""
        CREATE TABLE IF NOT EXISTS notifications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            worker_id INTEGER NOT NULL,
            message TEXT NOT NULL,
            link TEXT,
            created_at TEXT NOT NULL,
            is_read INTEGER DEFAULT 0
        )
    """)

    # SAFE DATABASE UPDATES
    add_column_if_missing(
        db, "workers", "login_pin", "TEXT DEFAULT '1234'"
    )

    add_column_if_missing(
        db, "stage_history", "worker_id", "INTEGER"
    )

    add_column_if_missing(
        db, "garments", "quantity", "INTEGER DEFAULT 1"
    )

    add_column_if_missing(
        db, "garments", "address", "TEXT"
    )

    add_column_if_missing(
        db, "garments", "customer_id", "INTEGER"
    )

    add_column_if_missing(
        db, "garments", "estimated_delivery", "TEXT"
    )

    # OWNER ACCOUNTS
    db.execute("""
        CREATE TABLE IF NOT EXISTS owners (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL
        )
    """)

    # CUSTOMER ACCOUNTS
    db.execute("""
        CREATE TABLE IF NOT EXISTS customers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            phone TEXT NOT NULL,
            password TEXT NOT NULL
        )
    """)

    # EMERGENCY JOB POSTS
    db.execute("""
        CREATE TABLE IF NOT EXISTS job_posts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            description TEXT,
            shift_date TEXT NOT NULL,
            start_time TEXT,
            end_time TEXT,
            hourly_pay REAL DEFAULT 0,
            status TEXT DEFAULT 'Open',
            created_at TEXT NOT NULL
        )
    """)

    # JOB APPLICATIONS
    db.execute("""
        CREATE TABLE IF NOT EXISTS job_applications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            job_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            phone TEXT NOT NULL,
            skills TEXT,
            status TEXT DEFAULT 'Pending',
            applied_at TEXT NOT NULL
        )
    """)

    # DEFAULT OWNER
    owner = db.execute(
        "SELECT id FROM owners WHERE username='admin'"
    ).fetchone()

    if not owner:
        db.execute("""
            INSERT INTO owners (username, password)
            VALUES ('admin', 'admin123')
        """)

    db.commit()
    db.close()


# =====================================================
# LOGIN PROTECTION
# =====================================================

def owner_required(function):

    @wraps(function)
    def wrapper(*args, **kwargs):

        if session.get("role") != "owner":
            flash("Please log in as the owner first.", "error")
            return redirect(url_for("owner_login"))

        return function(*args, **kwargs)

    return wrapper


def worker_required(function):

    @wraps(function)
    def wrapper(*args, **kwargs):

        if session.get("role") != "worker":
            flash("Please log in as a worker first.", "error")
            return redirect(url_for("worker_login"))

        return function(*args, **kwargs)

    return wrapper


def customer_required(function):

    @wraps(function)
    def wrapper(*args, **kwargs):

        if session.get("role") != "customer":
            flash("Please log in as a customer first.", "error")
            return redirect(url_for("customer_login"))

        return function(*args, **kwargs)

    return wrapper


# =====================================================
# HOME PAGE
# =====================================================
# =====================================================
# HOME PAGE - LOGIN SELECTION
# =====================================================

@app.route("/")
def home():
    session.clear()
    return render_template("login_options.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("home"))
# =====================================================
# OWNER LOGIN
# =====================================================

@app.route("/owner-login", methods=["GET", "POST"])
def owner_login():

    if request.method == "POST":

        username = request.form.get("username", "").strip()
        password = request.form.get("password", "").strip()

        db = get_database()

        owner = db.execute("""
            SELECT * FROM owners
            WHERE username=? AND password=?
        """, (username, password)).fetchone()

        db.close()

        if owner:

            session.clear()
            session["owner_id"] = owner["id"]
            session["role"] = "owner"

            return redirect(url_for("dashboard"))

        flash("Incorrect owner username or password.", "error")

    return render_template("owner_login.html")


@app.route("/owner-logout")
def owner_logout():

    session.clear()

    flash("You have logged out.", "success")

    return redirect(url_for("owner_login"))


# =====================================================
# OWNER DASHBOARD
# =====================================================

@app.route("/dashboard")
@owner_required
def dashboard():

    db = get_database()

    total = db.execute(
        "SELECT COUNT(*) FROM garments"
    ).fetchone()[0]

    washing = db.execute(
        "SELECT COUNT(*) FROM garments WHERE stage='Washing'"
    ).fetchone()[0]

    ready = db.execute("""
        SELECT COUNT(*) FROM garments
        WHERE stage IN ('Packing', 'Ready for Delivery')
    """).fetchone()[0]

    workers_count = db.execute(
        "SELECT COUNT(*) FROM workers"
    ).fetchone()[0]

    pending_deliveries = db.execute("""
        SELECT COUNT(*) FROM deliveries
        WHERE status!='Delivered'
    """).fetchone()[0]

    recent = db.execute("""
        SELECT g.*,
               h.changed_at AS last_updated,
               w.name AS last_worker

        FROM garments g

        LEFT JOIN stage_history h
        ON h.id = (
            SELECT MAX(h2.id)
            FROM stage_history h2
            WHERE h2.garment_id = g.id
        )

        LEFT JOIN workers w
        ON w.id = h.worker_id

        ORDER BY g.id DESC
        LIMIT 8
    """).fetchall()

    db.close()

    return render_template(
        "dashboard.html",
        total=total,
        washing=washing,
        ready=ready,
        workers_count=workers_count,
        pending_deliveries=pending_deliveries,
        recent=recent
    )


# =====================================================
# GARMENT MANAGEMENT
# =====================================================

@app.route("/garments", methods=["GET", "POST"])
@owner_required
def garments():

    db = get_database()

    if request.method == "POST":

        customer = request.form.get("customer", "").strip()
        garment = request.form.get("garment", "").strip()
        stage = request.form.get("stage", "Receiving")
        address = request.form.get("address", "").strip()

        try:
            quantity = max(
                1, int(request.form.get("quantity", 1))
            )
        except (ValueError, TypeError):
            quantity = 1

        estimated = request.form.get(
            "estimated_delivery", ""
        ).strip()

        if not customer or not garment or stage not in STAGES:

            db.close()

            flash("Please enter valid garment details.", "error")

            return redirect(url_for("garments"))

        now = current_time()

        cursor = db.execute("""
            INSERT INTO garments
            (
                customer,
                garment,
                stage,
                date_registered,
                quantity,
                address,
                estimated_delivery
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (
            customer,
            garment,
            stage,
            now,
            quantity,
            address,
            estimated
        ))

        garment_id = cursor.lastrowid

        db.execute("""
            INSERT INTO stage_history
            (garment_id, stage, changed_at, worker_id)
            VALUES (?, ?, ?, NULL)
        """, (garment_id, stage, now))

        db.commit()
        db.close()

        make_qr(garment_id)

        flash(
            f"Garment registered: LX{garment_id:03d}",
            "success"
        )

        return redirect(url_for("garments"))

    records = db.execute("""
        SELECT g.*,
               h.changed_at AS last_updated,
               w.name AS last_worker

        FROM garments g

        LEFT JOIN stage_history h
        ON h.id = (
            SELECT MAX(h2.id)
            FROM stage_history h2
            WHERE h2.garment_id = g.id
        )

        LEFT JOIN workers w
        ON w.id = h.worker_id

        ORDER BY g.id DESC
    """).fetchall()

    workers_list = db.execute(
        "SELECT * FROM workers ORDER BY name"
    ).fetchall()

    history = db.execute("""
        SELECT h.*,
               g.customer,
               g.garment,
               w.name AS worker_name

        FROM stage_history h

        JOIN garments g
        ON g.id = h.garment_id

        LEFT JOIN workers w
        ON w.id = h.worker_id

        ORDER BY h.id DESC
        LIMIT 50
    """).fetchall()

    db.close()

    return render_template(
        "garments.html",
        garments=records,
        workers=workers_list,
        history=history,
        stages=STAGES
    )


@app.route("/update_stage", methods=["POST"])
@owner_required
def update_stage():

    try:
        garment_id = int(request.form.get("garment_id", ""))
    except (ValueError, TypeError):

        flash("Invalid garment ID.", "error")

        return redirect(url_for("garments"))

    stage = request.form.get("new_stage", "")
    worker_id = request.form.get("worker_id") or None

    if stage not in STAGES:

        flash("Invalid stage.", "error")

        return redirect(url_for("garments"))

    db = get_database()

    garment = db.execute(
        "SELECT id FROM garments WHERE id=?",
        (garment_id,)
    ).fetchone()

    if not garment:

        db.close()

        flash("Garment not found.", "error")

        return redirect(url_for("garments"))

    if worker_id:

        worker = db.execute(
            "SELECT id FROM workers WHERE id=?",
            (worker_id,)
        ).fetchone()

        if not worker:

            db.close()

            flash("Invalid worker.", "error")

            return redirect(url_for("garments"))

    now = current_time()

    db.execute("""
        UPDATE garments
        SET stage=?
        WHERE id=?
    """, (stage, garment_id))

    db.execute("""
        INSERT INTO stage_history
        (garment_id, stage, changed_at, worker_id)
        VALUES (?, ?, ?, ?)
    """, (garment_id, stage, now, worker_id))

    if worker_id:

        db.execute("""
            INSERT INTO notifications
            (worker_id, message, link, created_at)
            VALUES (?, ?, ?, ?)
        """, (
            worker_id,
            f"Garment LX{garment_id:03d} assigned to you for {stage}.",
            url_for("worker_dashboard"),
            now
        ))

    db.commit()
    db.close()

    flash("Garment stage updated.", "success")

    return redirect(url_for("garments"))


@app.route("/edit_garment/<int:garment_id>", methods=["POST"])
@owner_required
def edit_garment(garment_id):

    customer = request.form.get("customer", "").strip()
    garment = request.form.get("garment", "").strip()
    address = request.form.get("address", "").strip()

    try:
        quantity = max(
            1, int(request.form.get("quantity", 1))
        )
    except (ValueError, TypeError):
        quantity = 1

    if not customer or not garment:

        flash("Customer and garment are required.", "error")

        return redirect(url_for("garments"))

    db = get_database()

    db.execute("""
        UPDATE garments
        SET customer=?, garment=?, address=?, quantity=?
        WHERE id=?
    """, (customer, garment, address, quantity, garment_id))

    db.commit()
    db.close()

    flash("Garment details updated.", "success")

    return redirect(url_for("garments"))


@app.route("/delete_garment/<int:garment_id>", methods=["POST"])
@owner_required
def delete_garment(garment_id):

    db = get_database()

    db.execute(
        "DELETE FROM stage_history WHERE garment_id=?",
        (garment_id,)
    )

    db.execute(
        "DELETE FROM deliveries WHERE garment_id=?",
        (garment_id,)
    )

    db.execute(
        "DELETE FROM garments WHERE id=?",
        (garment_id,)
    )

    db.commit()
    db.close()

    qr_file = QR_DIR / f"LX{garment_id:03d}.png"

    if qr_file.exists():
        qr_file.unlink()

    flash("Garment deleted.", "success")

    return redirect(url_for("garments"))


# =====================================================
# QR CODE AND TRACKING
# =====================================================

def make_qr(garment_id):

    tracking_url = url_for(
        "track_garment",
        garment_id=garment_id,
        _external=True
    )

    image = qrcode.make(tracking_url)

    image.save(
        QR_DIR / f"LX{garment_id:03d}.png"
    )


@app.route("/qr/<int:garment_id>")
def qr_code(garment_id):

    filename = f"LX{garment_id:03d}.png"

    path = QR_DIR / filename

    if not path.exists():

        db = get_database()

        garment = db.execute(
            "SELECT id FROM garments WHERE id=?",
            (garment_id,)
        ).fetchone()

        db.close()

        if not garment:
            return "Garment not found", 404

        make_qr(garment_id)

    return send_from_directory(QR_DIR, filename)


@app.route("/track/<int:garment_id>")
def track_garment(garment_id):

    db = get_database()

    garment = db.execute(
        "SELECT * FROM garments WHERE id=?",
        (garment_id,)
    ).fetchone()

    if not garment:

        db.close()

        return "Garment not found", 404

    history = db.execute("""
        SELECT h.*,
               w.name AS worker_name

        FROM stage_history h

        LEFT JOIN workers w
        ON w.id = h.worker_id

        WHERE h.garment_id=?

        ORDER BY h.id DESC
    """, (garment_id,)).fetchall()

    db.close()

    return render_template(
        "tracking.html",
        garment=garment,
        history=history
    )


# =====================================================
# WORKER MANAGEMENT - OWNER
# =====================================================

@app.route("/workers", methods=["GET", "POST"])
@owner_required
def workers():

    db = get_database()

    if request.method == "POST":

        name = request.form.get("name", "").strip()
        phone = request.form.get("phone", "").strip()
        skills = request.form.get("skills", "").strip()

        pin = request.form.get(
            "login_pin", "1234"
        ).strip() or "1234"

        if not name or not phone or not skills:

            db.close()

            flash("Please complete all worker details.", "error")

            return redirect(url_for("workers"))

        db.execute("""
            INSERT INTO workers
            (name, phone, skills, status, login_pin)

            VALUES (?, ?, ?, 'Available', ?)
        """, (name, phone, skills, pin))

        db.commit()
        db.close()

        flash("Worker added successfully.", "success")

        return redirect(url_for("workers"))

    worker_records = db.execute("""
        SELECT w.*,

        (
            SELECT COUNT(*)
            FROM stage_history h
            WHERE h.worker_id=w.id

        ) AS tasks_handled

        FROM workers w

        ORDER BY w.id DESC
    """).fetchall()

    db.close()

    return render_template(
        "workers.html",
        workers=worker_records,
        statuses=WORKER_STATUSES
    )


@app.route("/update_worker_status", methods=["POST"])
@owner_required
def update_worker_status():

    worker_id = request.form.get("worker_id")
    status = request.form.get("status")

    if status not in WORKER_STATUSES:

        flash("Invalid worker status.", "error")

        return redirect(url_for("workers"))

    db = get_database()

    db.execute("""
        UPDATE workers
        SET status=?
        WHERE id=?
    """, (status, worker_id))

    db.commit()
    db.close()

    flash("Worker status updated.", "success")

    return redirect(url_for("workers"))


# =====================================================
# WORKER LOGIN
# =====================================================

@app.route("/worker-login", methods=["GET", "POST"])
def worker_login():

    if request.method == "POST":

        phone = request.form.get("phone", "").strip()
        pin = request.form.get("pin", "").strip()

        db = get_database()

        worker = db.execute("""
            SELECT *
            FROM workers
            WHERE phone=? AND login_pin=?
        """, (phone, pin)).fetchone()

        db.close()

        if worker:

            session.clear()

            session["worker_id"] = worker["id"]
            session["worker_name"] = worker["name"]
            session["role"] = "worker"

            return redirect(url_for("worker_dashboard"))

        flash("Incorrect phone number or PIN.", "error")

    return render_template("worker_login.html")


# =====================================================
# WORKER DASHBOARD
# =====================================================

@app.route("/worker")
@worker_required
def worker_dashboard():

    worker_id = session["worker_id"]

    db = get_database()

    worker = db.execute(
        "SELECT * FROM workers WHERE id=?",
        (worker_id,)
    ).fetchone()

    # CURRENTLY ASSIGNED GARMENTS
    # Only the latest assignment for each garment is shown.

    tasks = db.execute("""
        SELECT
            h.stage,
            h.changed_at,
            g.id AS garment_id,
            g.customer,
            g.garment,
            g.quantity

        FROM stage_history h

        JOIN garments g
        ON g.id = h.garment_id

        WHERE h.id = (

            SELECT MAX(h2.id)

            FROM stage_history h2

            WHERE h2.garment_id = g.id

        )

        AND h.worker_id = ?

        AND h.stage != 'Delivered'

        ORDER BY h.id DESC

    """, (worker_id,)).fetchall()

    # WORKER DELIVERIES

    deliveries = db.execute("""
        SELECT d.*,
               g.garment

        FROM deliveries d

        JOIN garments g
        ON g.id = d.garment_id

        WHERE d.delivery_person_id = ?

        AND d.status != 'Delivered'

        ORDER BY d.id DESC

    """, (worker_id,)).fetchall()

    # NOTIFICATIONS

    notifications = db.execute("""
        SELECT *

        FROM notifications

        WHERE worker_id = ?

        ORDER BY id DESC

        LIMIT 30

    """, (worker_id,)).fetchall()

    # UNREAD NOTIFICATIONS

    unread = db.execute("""
        SELECT COUNT(*)

        FROM notifications

        WHERE worker_id = ?

        AND is_read = 0

    """, (worker_id,)).fetchone()[0]

    db.close()

    return render_template(
        "worker_dashboard.html",

        worker=worker,
        tasks=tasks,
        deliveries=deliveries,
        notifications=notifications,
        unread=unread,

        statuses=DELIVERY_STATUSES,
        worker_statuses=WORKER_STATUSES,
        stages=STAGES
    )


# =====================================================
# WORKER AVAILABILITY UPDATE - NEW
# =====================================================

@app.route("/worker-update-availability", methods=["POST"])
@worker_required
def worker_update_availability():

    status = request.form.get("status")

    if status not in WORKER_STATUSES:

        flash("Invalid availability status.", "error")

        return redirect(url_for("worker_dashboard"))

    db = get_database()

    db.execute("""
        UPDATE workers

        SET status = ?

        WHERE id = ?

    """, (status, session["worker_id"]))

    db.commit()
    db.close()

    flash("Your availability has been updated.", "success")

    return redirect(url_for("worker_dashboard"))

# =====================================================
# WORKER QR SCAN - VERIFY ASSIGNED GARMENT
# =====================================================

@app.route("/worker-scan-details/<int:garment_id>")
@worker_required
def worker_scan_details(garment_id):

    worker_id = session["worker_id"]

    db = get_database()

    garment = db.execute("""
        SELECT
            g.id,
            g.customer,
            g.garment,
            g.quantity,
            h.stage,
            h.changed_at,
            h.worker_id

        FROM garments g

        JOIN stage_history h
        ON h.id = (
            SELECT MAX(h2.id)
            FROM stage_history h2
            WHERE h2.garment_id = g.id
        )

        WHERE g.id = ?

    """, (garment_id,)).fetchone()

    db.close()

    if not garment:
        return jsonify({
            "error": "Garment not found."
        }), 404

    if garment["worker_id"] != worker_id:
        return jsonify({
            "error": "This garment is not assigned to you."
        }), 403

    if garment["stage"] == "Delivered":
        return jsonify({
            "error": "This garment has already been delivered."
        }), 400

    return jsonify({
        "id": garment["id"],
        "customer": garment["customer"],
        "garment": garment["garment"],
        "quantity": garment["quantity"],
        "stage": garment["stage"],
        "changed_at": garment["changed_at"]
    })
# =====================================================
# WORKER GARMENT STAGE UPDATE - NEW
# =====================================================

@app.route("/worker-update-stage", methods=["POST"])
@worker_required
def worker_update_stage():

    try:
        garment_id = int(
            request.form.get("garment_id", "")
        )
    except (ValueError, TypeError):

        flash("Invalid garment ID.", "error")

        return redirect(url_for("worker_dashboard"))

    stage = request.form.get("stage")

    if stage not in STAGES or stage == "Delivered":

        flash("Invalid garment stage.", "error")

        return redirect(url_for("worker_dashboard"))

    worker_id = session["worker_id"]

    db = get_database()

    # CHECK CURRENT ASSIGNMENT

    assignment = db.execute("""
        SELECT worker_id

        FROM stage_history

        WHERE garment_id = ?

        ORDER BY id DESC

        LIMIT 1

    """, (garment_id,)).fetchone()

    if not assignment or assignment["worker_id"] != worker_id:

        db.close()

        flash(
            "This garment is not currently assigned to you.",
            "error"
        )

        return redirect(url_for("worker_dashboard"))

    now = current_time()

    # UPDATE GARMENT

    db.execute("""
        UPDATE garments

        SET stage = ?

        WHERE id = ?

    """, (stage, garment_id))

    # SAVE STAGE HISTORY

    db.execute("""
        INSERT INTO stage_history
        (garment_id, stage, changed_at, worker_id)

        VALUES (?, ?, ?, ?)

    """, (garment_id, stage, now, worker_id))

    db.commit()
    db.close()

    flash(
        "Garment stage updated successfully!",
        "success"
    )

    return redirect(url_for("worker_dashboard"))


# =====================================================
# WORKER NOTIFICATIONS
# =====================================================

@app.route("/worker-notifications")
@worker_required
def worker_notifications():

    db = get_database()

    rows = db.execute("""
        SELECT id,
               message,
               link,
               created_at,
               is_read

        FROM notifications

        WHERE worker_id = ?

        AND is_read = 0

        ORDER BY id DESC

    """, (session["worker_id"],)).fetchall()

    db.close()

    return jsonify([
        dict(row) for row in rows
    ])


@app.route(
    "/mark-notification-read/<int:notification_id>",
    methods=["POST"]
)
@worker_required
def mark_notification_read(notification_id):

    db = get_database()

    db.execute("""
        UPDATE notifications

        SET is_read = 1

        WHERE id = ?

        AND worker_id = ?

    """, (notification_id, session["worker_id"]))

    db.commit()
    db.close()

    flash("Notification marked as read.", "success")

    return redirect(url_for("worker_dashboard"))


# =====================================================
# WORKER DELIVERY UPDATE
# =====================================================

@app.route("/worker-update-delivery", methods=["POST"])
@worker_required
def worker_update_delivery():

    delivery_id = request.form.get("delivery_id")
    status = request.form.get("status")

    if status not in DELIVERY_STATUSES:

        flash("Invalid delivery status.", "error")

        return redirect(url_for("worker_dashboard"))

    db = get_database()

    delivery = db.execute("""
        SELECT garment_id

        FROM deliveries

        WHERE id = ?

        AND delivery_person_id = ?

    """, (delivery_id, session["worker_id"])).fetchone()

    if not delivery:

        db.close()

        flash("Delivery not assigned to you.", "error")

        return redirect(url_for("worker_dashboard"))

    now = current_time()

    db.execute("""
        UPDATE deliveries

        SET status=?,
            updated_at=?

        WHERE id=?

    """, (status, now, delivery_id))

    if status == "Delivered":

        db.execute("""
            UPDATE garments

            SET stage='Delivered'

            WHERE id=?

        """, (delivery["garment_id"],))

        db.execute("""
            INSERT INTO stage_history
            (garment_id, stage, changed_at, worker_id)

            VALUES (?, 'Delivered', ?, ?)

        """, (
            delivery["garment_id"],
            now,
            session["worker_id"]
        ))

    db.commit()
    db.close()

    flash("Delivery status updated.", "success")

    return redirect(url_for("worker_dashboard"))


@app.route("/worker-logout")
def worker_logout():

    session.clear()

    return redirect(url_for("worker_login"))


# =====================================================
# BACKUP WORKER ALLOCATION
# =====================================================

@app.route("/allocation", methods=["GET", "POST"])
@owner_required
def allocation():

    stage = request.values.get("stage", "Washing")

    db = get_database()

    if request.method == "POST":

        worker_id = request.form.get("worker_id")
        garment_id = request.form.get("garment_id")

        stage = request.form.get("stage", "Washing")

        worker = db.execute("""
            SELECT *

            FROM workers

            WHERE id = ?

            AND status = 'Available'

        """, (worker_id,)).fetchone()

        garment = db.execute(
            "SELECT * FROM garments WHERE id=?",
            (garment_id,)
        ).fetchone()

        if worker and garment and stage in STAGES:

            now = current_time()

            db.execute("""
                UPDATE garments

                SET stage=?

                WHERE id=?

            """, (stage, garment_id))

            db.execute("""
                INSERT INTO stage_history
                (garment_id, stage, changed_at, worker_id)

                VALUES (?, ?, ?, ?)

            """, (garment_id, stage, now, worker_id))

            db.execute("""
                INSERT INTO notifications
                (worker_id, message, link, created_at)

                VALUES (?, ?, ?, ?)

            """, (
                worker_id,
                f"New garment LX{int(garment_id):03d} assigned for {stage}.",
                url_for("worker_dashboard"),
                now
            ))

            db.commit()
            db.close()

            flash("Worker assigned successfully.", "success")

            return redirect(url_for("allocation"))

        flash(
            "Choose a valid available worker and garment.",
            "error"
        )

    available_workers = db.execute("""
        SELECT w.*,

        (
            SELECT COUNT(*)

            FROM stage_history h

            WHERE h.worker_id = w.id

            AND date(h.changed_at) = date('now', 'localtime')

        ) AS todays_tasks

        FROM workers w

        WHERE w.status = 'Available'

        ORDER BY todays_tasks ASC

    """).fetchall()

    garments_list = db.execute("""
        SELECT *

        FROM garments

        WHERE stage != 'Delivered'

        ORDER BY id DESC

    """).fetchall()

    db.close()

    matching_workers = [
        worker
        for worker in available_workers
        if stage.lower() in worker["skills"].lower()
    ]

    return render_template(
        "allocation.html",
        stage=stage,
        workers=matching_workers,
        garments=garments_list,
        stages=STAGES
    )


# =====================================================
# DELIVERY MANAGEMENT - OWNER
# =====================================================

@app.route("/deliveries", methods=["GET", "POST"])
@owner_required
def deliveries():

    db = get_database()

    if request.method == "POST":

        garment_id = request.form.get("garment_id")
        address = request.form.get("address", "").strip()

        person = request.form.get(
            "delivery_person_id"
        ) or None

        garment = db.execute(
            "SELECT customer FROM garments WHERE id=?",
            (garment_id,)
        ).fetchone()

        if not garment:

            db.close()

            flash("Choose a valid garment.", "error")

            return redirect(url_for("deliveries"))

        now = current_time()

        db.execute("""
            INSERT INTO deliveries

            (
                garment_id,
                customer,
                address,
                delivery_person_id,
                status,
                created_at,
                updated_at
            )

            VALUES (?, ?, ?, ?, 'Pending', ?, ?)

        """, (
            garment_id,
            garment["customer"],
            address,
            person,
            now,
            now
        ))

        db.execute("""
            UPDATE garments

            SET stage='Ready for Delivery'

            WHERE id=?

        """, (garment_id,))

        db.execute("""
            INSERT INTO stage_history
            (garment_id, stage, changed_at, worker_id)

            VALUES (?, 'Ready for Delivery', ?, NULL)

        """, (garment_id, now))

        if person:

            db.execute("""
                INSERT INTO notifications
                (worker_id, message, link, created_at)

                VALUES (?, ?, ?, ?)

            """, (
                person,
                f"New delivery assigned for {garment['customer']}.",
                url_for("worker_dashboard"),
                now
            ))

        db.commit()
        db.close()

        flash(
            "Delivery created and worker notified.",
            "success"
        )

        return redirect(url_for("deliveries"))

    delivery_records = db.execute("""
        SELECT d.*,
               g.garment,
               w.name AS delivery_person

        FROM deliveries d

        JOIN garments g
        ON g.id = d.garment_id

        LEFT JOIN workers w
        ON w.id = d.delivery_person_id

        ORDER BY d.id DESC

    """).fetchall()

    ready_garments = db.execute("""
        SELECT g.*

        FROM garments g

        WHERE g.stage IN (
            'Packing',
            'Ready for Delivery'
        )

        AND NOT EXISTS (

            SELECT 1

            FROM deliveries d

            WHERE d.garment_id = g.id

            AND d.status != 'Delivered'

        )

        ORDER BY g.id DESC

    """).fetchall()

    delivery_workers = db.execute("""
        SELECT *

        FROM workers

        WHERE status = 'Available'

        ORDER BY name

    """).fetchall()

    db.close()

    return render_template(
        "deliveries.html",
        deliveries=delivery_records,
        garments=ready_garments,
        workers=delivery_workers,
        statuses=DELIVERY_STATUSES
    )


@app.route("/update_delivery", methods=["POST"])
@owner_required
def update_delivery():

    delivery_id = request.form.get("delivery_id")
    status = request.form.get("status")

    person = request.form.get(
        "delivery_person_id"
    ) or None

    if status not in DELIVERY_STATUSES:

        flash("Invalid delivery status.", "error")

        return redirect(url_for("deliveries"))

    db = get_database()

    delivery = db.execute(
        "SELECT garment_id FROM deliveries WHERE id=?",
        (delivery_id,)
    ).fetchone()

    if not delivery:

        db.close()

        flash("Delivery not found.", "error")

        return redirect(url_for("deliveries"))

    now = current_time()

    db.execute("""
        UPDATE deliveries

        SET status=?,
            delivery_person_id=?,
            updated_at=?

        WHERE id=?

    """, (status, person, now, delivery_id))

    if person:

        db.execute("""
            INSERT INTO notifications
            (worker_id, message, link, created_at)

            VALUES (?, ?, ?, ?)

        """, (
            person,
            f"Delivery #{delivery_id} has been assigned to you.",
            url_for("worker_dashboard"),
            now
        ))

    if status == "Delivered":

        db.execute("""
            UPDATE garments

            SET stage='Delivered'

            WHERE id=?

        """, (delivery["garment_id"],))

        db.execute("""
            INSERT INTO stage_history
            (garment_id, stage, changed_at, worker_id)

            VALUES (?, 'Delivered', ?, NULL)

        """, (delivery["garment_id"], now))

    db.commit()
    db.close()

    flash("Delivery updated.", "success")

    return redirect(url_for("deliveries"))


# =====================================================
# DELAY ALERTS
# =====================================================

@app.route("/alerts")
@owner_required
def alerts():

    db = get_database()

    records = db.execute("""
        SELECT g.*,
               h.changed_at AS last_updated,
               w.name AS last_worker

        FROM garments g

        LEFT JOIN stage_history h

        ON h.id = (
            SELECT MAX(h2.id)

            FROM stage_history h2

            WHERE h2.garment_id = g.id
        )

        LEFT JOIN workers w
        ON w.id = h.worker_id

        WHERE g.stage != 'Delivered'

    """).fetchall()

    db.close()

    now = datetime.now()

    overdue = []

    for garment in records:

        stamp = (
            garment["last_updated"]
            or garment["date_registered"]
        )

        try:

            recorded_time = datetime.strptime(
                stamp,
                "%Y-%m-%d %H:%M:%S"
            )

        except ValueError:
            continue

        hours = (
            now - recorded_time
        ).total_seconds() / 3600

        if hours >= 24:

            overdue.append({
                "garment": garment,
                "hours": round(hours, 1)
            })

    return render_template(
        "alerts.html",
        alerts=overdue
    )


# =====================================================
# CUSTOMER SIGNUP
# =====================================================

@app.route("/customer-signup", methods=["GET", "POST"])
def customer_signup():

    if request.method == "POST":

        name = request.form.get("name", "").strip()

        email = request.form.get(
            "email", ""
        ).strip().lower()

        phone = request.form.get("phone", "").strip()

        password = request.form.get("password", "").strip()

        if not all([name, email, phone, password]):

            flash("Please fill all fields.", "error")

            return redirect(url_for("customer_signup"))

        db = get_database()

        try:

            db.execute("""
                INSERT INTO customers
                (name, email, phone, password)

                VALUES (?, ?, ?, ?)

            """, (name, email, phone, password))

            db.commit()

            flash(
                "Account created. Please log in.",
                "success"
            )

        except sqlite3.IntegrityError:

            flash(
                "This email is already registered.",
                "error"
            )

        db.close()

        return redirect(url_for("customer_login"))

    return render_template("customer_signup.html")


# =====================================================
# CUSTOMER LOGIN
# =====================================================

@app.route("/customer-login", methods=["GET", "POST"])
def customer_login():

    if request.method == "POST":

        email = request.form.get(
            "email", ""
        ).strip().lower()

        password = request.form.get(
            "password", ""
        ).strip()

        db = get_database()

        customer = db.execute("""
            SELECT *

            FROM customers

            WHERE email=? AND password=?

        """, (email, password)).fetchone()

        db.close()

        if customer:

            session.clear()

            session["customer_id"] = customer["id"]
            session["customer_name"] = customer["name"]
            session["role"] = "customer"

            return redirect(url_for("customer_dashboard"))

        flash("Incorrect email or password.", "error")

    return render_template("customer_login.html")


@app.route("/customer-logout")
def customer_logout():

    session.clear()

    return redirect(url_for("customer_login"))


# =====================================================
# CUSTOMER DASHBOARD
# =====================================================

@app.route("/customer")
@customer_required
def customer_dashboard():

    db = get_database()

    customer = db.execute(
        "SELECT * FROM customers WHERE id=?",
        (session["customer_id"],)
    ).fetchone()

    garments_list = db.execute("""
        SELECT *

        FROM garments

        WHERE customer_id=?

        ORDER BY id DESC

    """, (session["customer_id"],)).fetchall()

    db.close()

    return render_template(
        "customer_dashboard.html",
        customer=customer,
        garments=garments_list
    )


# =====================================================
# CUSTOMER ORDER REGISTRATION
# =====================================================

@app.route("/customer-order", methods=["GET", "POST"])
@customer_required
def customer_order():

    if request.method == "POST":

        garment = request.form.get(
            "garment", ""
        ).strip()

        address = request.form.get(
            "address", ""
        ).strip()

        try:

            quantity = max(
                1,
                int(request.form.get("quantity", 1))
            )

        except (ValueError, TypeError):

            quantity = 1

        estimated = request.form.get(
            "estimated_delivery", ""
        ).strip()

        if not garment or not address:

            flash(
                "Please enter garment and delivery address.",
                "error"
            )

            return redirect(url_for("customer_order"))

        db = get_database()

        customer = db.execute(
            "SELECT * FROM customers WHERE id=?",
            (session["customer_id"],)
        ).fetchone()

        now = current_time()

        cursor = db.execute("""
            INSERT INTO garments

            (
                customer,
                garment,
                stage,
                date_registered,
                quantity,
                address,
                customer_id,
                estimated_delivery
            )

            VALUES (?, ?, 'Receiving', ?, ?, ?, ?, ?)

        """, (
            customer["name"],
            garment,
            now,
            quantity,
            address,
            session["customer_id"],
            estimated
        ))

        garment_id = cursor.lastrowid

        db.execute("""
            INSERT INTO stage_history
            (garment_id, stage, changed_at)

            VALUES (?, 'Receiving', ?)

        """, (garment_id, now))

        db.commit()
        db.close()

        make_qr(garment_id)

        flash(
            f"Order placed! Your tracking ID is LX{garment_id:03d}.",
            "success"
        )

        return redirect(url_for("customer_dashboard"))

    return render_template("customer_order.html")


# =====================================================
# EMERGENCY WORKER JOBS
# =====================================================

@app.route("/jobs")
def jobs():

    db = get_database()

    job_posts = db.execute("""
        SELECT *

        FROM job_posts

        WHERE status='Open'

        ORDER BY id DESC

    """).fetchall()

    db.close()

    return render_template(
        "jobs.html",
        jobs=job_posts
    )


@app.route("/post-job", methods=["GET", "POST"])
@owner_required
def post_job():

    if request.method == "POST":

        title = request.form.get(
            "title", ""
        ).strip()

        description = request.form.get(
            "description", ""
        ).strip()

        shift_date = request.form.get(
            "shift_date", ""
        ).strip()

        start_time = request.form.get(
            "start_time", ""
        ).strip()

        end_time = request.form.get(
            "end_time", ""
        ).strip()

        try:

            hourly_pay = float(
                request.form.get("hourly_pay", 0)
            )

        except (ValueError, TypeError):

            hourly_pay = 0

        if not title or not shift_date:

            flash(
                "Job title and shift date are required.",
                "error"
            )

            return redirect(url_for("post_job"))

        db = get_database()

        db.execute("""
            INSERT INTO job_posts

            (
                title,
                description,
                shift_date,
                start_time,
                end_time,
                hourly_pay,
                status,
                created_at
            )

            VALUES (?, ?, ?, ?, ?, ?, 'Open', ?)

        """, (
            title,
            description,
            shift_date,
            start_time,
            end_time,
            hourly_pay,
            current_time()
        ))

        db.commit()
        db.close()

        flash("Emergency shift posted.", "success")

        return redirect(url_for("jobs"))

    return render_template("post_job.html")


@app.route("/apply-job/<int:job_id>", methods=["GET", "POST"])
def apply_job(job_id):

    db = get_database()

    job = db.execute("""
        SELECT *

        FROM job_posts

        WHERE id=?

        AND status='Open'

    """, (job_id,)).fetchone()

    if not job:

        db.close()

        return "Job not found or closed.", 404

    if request.method == "POST":

        name = request.form.get(
            "name", ""
        ).strip()

        phone = request.form.get(
            "phone", ""
        ).strip()

        skills = request.form.get(
            "skills", ""
        ).strip()

        if not name or not phone:

            db.close()

            flash(
                "Name and phone are required.",
                "error"
            )

            return redirect(
                url_for("apply_job", job_id=job_id)
            )

        db.execute("""
            INSERT INTO job_applications

            (
                job_id,
                name,
                phone,
                skills,
                status,
                applied_at
            )

            VALUES (?, ?, ?, ?, 'Pending', ?)

        """, (
            job_id,
            name,
            phone,
            skills,
            current_time()
        ))

        db.commit()
        db.close()

        flash(
            "Application submitted successfully.",
            "success"
        )

        return redirect(url_for("jobs"))

    db.close()

    return render_template(
        "apply_job.html",
        job=job
    )


@app.route("/applications")
@owner_required
def applications():

    db = get_database()

    records = db.execute("""
        SELECT a.*,
               j.title,
               j.shift_date

        FROM job_applications a

        JOIN job_posts j
        ON j.id = a.job_id

        ORDER BY a.id DESC

    """).fetchall()

    db.close()

    return render_template(
        "applications.html",
        applications=records
    )


@app.route(
    "/update-application/<int:application_id>",
    methods=["POST"]
)
@owner_required
def update_application(application_id):

    status = request.form.get("status")

    if status not in [
        "Pending",
        "Accepted",
        "Rejected"
    ]:

        flash("Invalid application status.", "error")

        return redirect(url_for("applications"))

    db = get_database()

    db.execute("""
        UPDATE job_applications

        SET status=?

        WHERE id=?

    """, (status, application_id))

    db.commit()
    db.close()

    flash("Application updated.", "success")

    return redirect(url_for("applications"))


# =====================================================
# EXTERNAL DELIVERY LINKS
# =====================================================

@app.route("/delivery-services")
@owner_required
def delivery_services():

    return render_template("delivery_services.html")


# =====================================================
# HEALTH CHECK
# =====================================================

@app.route("/health")
def health():

    return {
        "status": "ok",
        "message": "V Clean Laundry application is running"
    }


# =====================================================
# RUN APPLICATION
# =====================================================

if __name__ == "__main__":

    create_database()

    app.run(debug=True)