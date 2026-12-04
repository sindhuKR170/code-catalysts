"""
SQLite database module for the Regional Language Voice Complaint and Support System.

Preserves existing complaint records via safe backward-compatible migrations and
adds:
- Extended citizen/translation/urgency/remarks fields on `complaints`
- `notifications` table for instant persistent admin/receiver alerts
- `complaint_history` table for full audit trail of status, urgency, department, and remarks
"""

from datetime import datetime, timedelta
import os
import shutil
import sqlite3

from werkzeug.security import check_password_hash, generate_password_hash

from classifier import classify_complaint, get_classification_config

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DB_PATH = os.path.join(BASE_DIR, "complaints.db")

VALID_CATEGORIES = (
    "Water",
    "Electricity",
    "Road",
    "Healthcare",
    "Sanitation",
    "Other",
)
VALID_STATUSES = ("Pending", "In Progress", "Resolved", "Rejected")
VALID_URGENCIES = ("High", "Medium", "Low")
VALID_DEPARTMENTS = (
    "Water Department",
    "Electricity Department",
    "Road Maintenance Department",
    "Health Department",
    "Sanitation Department",
    "General Administration",
)


def get_connection(db_path=None):
    """Create and return a SQLite database connection with Row factory."""
    path = db_path or DEFAULT_DB_PATH
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _row_to_dict(row):
    """Convert a sqlite3.Row object to a standard Python dictionary."""
    if row is None:
        return None
    return dict(row)


def init_db(db_path=None, seed_samples=True):
    """Initialize tables and safely migrate existing SQLite schemas."""
    conn = get_connection(db_path)
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS complaints (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                complaint_id TEXT UNIQUE NOT NULL,
                citizen_name TEXT NOT NULL DEFAULT 'Citizen',
                contact_info TEXT NOT NULL DEFAULT '',
                location TEXT NOT NULL DEFAULT 'Not specified',
                original_language TEXT NOT NULL,
                original_text TEXT NOT NULL,
                english_translation TEXT NOT NULL,
                translation_source TEXT NOT NULL DEFAULT 'Manual Translation',
                translation_status TEXT NOT NULL DEFAULT 'Completed',
                speech_provider TEXT NOT NULL DEFAULT 'Browser Web Speech API',
                category TEXT NOT NULL,
                urgency TEXT NOT NULL,
                urgency_reason TEXT NOT NULL DEFAULT '',
                assigned_department TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'Pending',
                admin_remarks TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL DEFAULT ''
            )
            """
        )

        _migrate_complaints_table(conn, db_path=db_path)

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS notifications (
                notification_id INTEGER PRIMARY KEY AUTOINCREMENT,
                complaint_id TEXT NOT NULL,
                title TEXT NOT NULL,
                citizen_name TEXT NOT NULL,
                original_language TEXT NOT NULL,
                category TEXT NOT NULL,
                department TEXT NOT NULL,
                location TEXT NOT NULL,
                urgency TEXT NOT NULL,
                problem_summary TEXT NOT NULL,
                message TEXT NOT NULL,
                is_read INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                FOREIGN KEY (complaint_id) REFERENCES complaints(complaint_id)
            )
            """
        )

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS complaint_history (
                history_id INTEGER PRIMARY KEY AUTOINCREMENT,
                complaint_id TEXT NOT NULL,
                action_type TEXT NOT NULL DEFAULT 'Status Update',
                previous_status TEXT NOT NULL,
                new_status TEXT NOT NULL,
                previous_category TEXT NOT NULL DEFAULT '',
                new_category TEXT NOT NULL DEFAULT '',
                previous_urgency TEXT NOT NULL DEFAULT '',
                new_urgency TEXT NOT NULL DEFAULT '',
                previous_department TEXT NOT NULL DEFAULT '',
                new_department TEXT NOT NULL DEFAULT '',
                admin_remarks TEXT NOT NULL DEFAULT '',
                changed_by TEXT NOT NULL DEFAULT 'Admin',
                changed_at TEXT NOT NULL,
                FOREIGN KEY (complaint_id) REFERENCES complaints(complaint_id)
            )
            """
        )

        _migrate_history_table(conn, db_path=db_path)

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY AUTOINCREMENT,
                full_name TEXT NOT NULL,
                contact_identifier TEXT UNIQUE NOT NULL,
                email TEXT NOT NULL DEFAULT '',
                phone TEXT NOT NULL DEFAULT '',
                password_hash TEXT NOT NULL,
                preferred_language TEXT NOT NULL DEFAULT 'English',
                created_at TEXT NOT NULL
            )
            """
        )

        conn.commit()

        if seed_samples:
            count = conn.execute("SELECT COUNT(*) FROM complaints").fetchone()[0]
            if count == 0:
                _seed_initial_complaints(conn)

        _backfill_legacy_metadata(conn)
    finally:
        conn.close()


def _backup_database_file(db_path=None):
    """Create a timestamped backup of the SQLite file before applying schema changes."""
    target = db_path or DEFAULT_DB_PATH
    if target and target != ":memory:" and os.path.exists(target):
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_path = f"{target}.bak_{stamp}"
        shutil.copy2(target, backup_path)


def _migrate_complaints_table(conn, db_path=None):
    """Safely add new columns to an existing complaints table without data loss."""
    existing_cols = {
        row["name"]
        for row in conn.execute("PRAGMA table_info(complaints)").fetchall()
    }
    required_columns = {
        "citizen_name": "TEXT NOT NULL DEFAULT 'Citizen'",
        "contact_info": "TEXT NOT NULL DEFAULT ''",
        "location": "TEXT NOT NULL DEFAULT 'Not specified'",
        "translation_status": "TEXT NOT NULL DEFAULT 'Completed'",
        "speech_provider": "TEXT NOT NULL DEFAULT 'Browser Web Speech API'",
        "urgency_reason": "TEXT NOT NULL DEFAULT ''",
        "admin_remarks": "TEXT NOT NULL DEFAULT ''",
        "updated_at": "TEXT NOT NULL DEFAULT ''",
        "user_id": "INTEGER DEFAULT NULL",
        "latitude": "REAL DEFAULT NULL",
        "longitude": "REAL DEFAULT NULL",
        "location_source": "TEXT NOT NULL DEFAULT 'Manual'",
        "original_urgency": "TEXT NOT NULL DEFAULT ''",
        "similar_complaints_count": "INTEGER NOT NULL DEFAULT 0",
    }

    missing = [
        (col_name, col_def)
        for col_name, col_def in required_columns.items()
        if col_name not in existing_cols
    ]
    if missing:
        _backup_database_file(db_path)
        for col_name, col_def in missing:
            conn.execute(f"ALTER TABLE complaints ADD COLUMN {col_name} {col_def}")
        conn.commit()


def _migrate_history_table(conn, db_path=None):
    """Safely add category tracking columns to complaint_history if missing."""
    existing_cols = {
        row["name"]
        for row in conn.execute("PRAGMA table_info(complaint_history)").fetchall()
    }
    required_columns = {
        "previous_category": "TEXT NOT NULL DEFAULT ''",
        "new_category": "TEXT NOT NULL DEFAULT ''",
    }
    missing = [
        (col_name, col_def)
        for col_name, col_def in required_columns.items()
        if col_name not in existing_cols
    ]
    if missing:
        _backup_database_file(db_path)
        for col_name, col_def in missing:
            conn.execute(
                f"ALTER TABLE complaint_history ADD COLUMN {col_name} {col_def}"
            )
        conn.commit()


def _backfill_legacy_metadata(conn):
    """Populate missing urgency_reason/updated_at/history for pre-migration records."""
    rows = conn.execute("SELECT * FROM complaints").fetchall()
    for row in rows:
        updates = []
        params = []
        if not (row["urgency_reason"] or "").strip():
            result = classify_complaint(row["english_translation"], row["original_text"])
            updates.append("urgency_reason = ?")
            params.append(result["urgency_reason"])
        if not (row["original_urgency"] or "").strip():
            updates.append("original_urgency = ?")
            params.append(row["urgency"])
        if not (row["updated_at"] or "").strip():
            updates.append("updated_at = ?")
            params.append(row["created_at"])

        if updates:
            params.append(row["id"])
            conn.execute(
                f"UPDATE complaints SET {', '.join(updates)} WHERE id = ?",
                params,
            )

        hist_count = conn.execute(
            "SELECT COUNT(*) FROM complaint_history WHERE complaint_id = ?",
            (row["complaint_id"],),
        ).fetchone()[0]
        if hist_count == 0:
            conn.execute(
                """
                INSERT INTO complaint_history (
                    complaint_id, action_type, previous_status, new_status,
                    previous_category, new_category,
                    previous_urgency, new_urgency, previous_department, new_department,
                    admin_remarks, changed_by, changed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    row["complaint_id"],
                    "Complaint Registered",
                    "New",
                    row["status"],
                    "",
                    row["category"],
                    "",
                    row["urgency"],
                    "",
                    row["assigned_department"],
                    "Initial complaint record preserved in system.",
                    row["citizen_name"] or "Citizen",
                    row["created_at"],
                ),
            )
    conn.commit()


def _seed_initial_complaints(conn):
    """Insert initial realistic demo complaints only if the database is brand new."""
    samples = [
        (
            "Aarav Sharma",
            "9800001101",
            "Gandhi Nagar",
            "Hindi",
            "हमारे मोहल्ले में कल रात से बिजली नहीं है और ट्रांसफार्मर से चिंगारी निकल रही है।",
            "There has been no electricity in our neighborhood since last night and sparks are coming from the transformer.",
            "Seeded Demo Record",
            "Completed",
            "Browser Web Speech API",
            "Electricity",
            "High",
            "Classified as HIGH urgency due to immediate safety/emergency indicators: sparks.",
            "Electricity Department",
            "Pending",
            "",
            "2026-12-01 09:15:00",
        ),
        (
            "Meena Sundaram",
            "",
            "Anna Salai",
            "Tamil",
            "எங்கள் தெருவில் பெரிய குழி உள்ளது, மழை நீரால் போக்குவரத்து பாதிக்கப்பட்டுள்ளது.",
            "There is a large pothole on our street, and traffic is affected due to rainwater.",
            "Seeded Demo Record",
            "Completed",
            "Browser Web Speech API",
            "Road",
            "Medium",
            "Classified as MEDIUM urgency due to service disruption or infrastructure repair indicators: pothole.",
            "Road Maintenance Department",
            "In Progress",
            "Assigned to road inspection engineer.",
            "2026-12-01 14:30:00",
        ),
        (
            "Suresh Reddy",
            "9800001103",
            "Madhapur",
            "Telugu",
            "ప్రాథమిక ఆరోగ్య కేంద్రంలో అత్యవసర మందులు మరియు డాక్టర్ అందుబాటులో లేరు.",
            "Emergency medicines and a doctor are not available at the primary health center.",
            "Seeded Demo Record",
            "Completed",
            "Browser Web Speech API",
            "Healthcare",
            "High",
            "Classified as HIGH urgency due to immediate safety/emergency indicators: emergency.",
            "Health Department",
            "Pending",
            "",
            "2026-12-02 08:45:00",
        ),
        (
            "Priya Nair",
            "",
            "MG Road Market",
            "English",
            "Garbage bins near the market have not been cleared for two days.",
            "Garbage bins near the market have not been cleared for two days.",
            "Direct (English)",
            "Completed",
            "Manual Entry",
            "Sanitation",
            "Low",
            "Classified as LOW urgency because the complaint describes a routine garbage collection delay.",
            "Sanitation Department",
            "Resolved",
            "Sanitation truck cleared the market bins.",
            "2026-12-02 10:10:00",
        ),
    ]

    for item in samples:
        created_at = item[-1]
        cursor = conn.execute(
            """
            INSERT INTO complaints (
                complaint_id, citizen_name, contact_info, location,
                original_language, original_text, english_translation,
                translation_source, translation_status, speech_provider,
                category, urgency, urgency_reason, assigned_department,
                status, admin_remarks, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            ("TEMP", *item, created_at),
        )
        row_id = cursor.lastrowid
        generated_id = f"CMP-{1000 + row_id}"
        conn.execute(
            "UPDATE complaints SET complaint_id = ? WHERE id = ?",
            (generated_id, row_id),
        )
    conn.commit()


def _build_notification_message(
    citizen_name,
    category,
    department,
    location,
    urgency,
    english_translation,
    original_text,
):
    """Build a clear, factual receiver notification message from real complaint data."""
    problem_text = (english_translation or "").strip() or (original_text or "").strip()
    summary = problem_text if len(problem_text) <= 220 else problem_text[:217].rstrip() + "..."
    loc_clean = (location or "").strip()
    loc_phrase = f" in {loc_clean}" if loc_clean and loc_clean.lower() != "not specified" else ""
    urgency_label = urgency.upper()

    if urgency_label == "HIGH":
        action_note = "Please review and take immediate appropriate action."
    elif urgency_label == "MEDIUM":
        action_note = "Please review and schedule departmental action."
    else:
        action_note = "Please review and handle as part of routine operations."

    message = (
        f"{citizen_name} has reported a {category.lower()}-related problem{loc_phrase}. "
        f"{summary} This complaint has been classified as {urgency_label} urgency "
        f"and assigned to {department}. {action_note}"
    )
    return summary, message


def create_complaint(
    original_language,
    original_text,
    english_translation,
    category,
    urgency,
    assigned_department,
    translation_source="Manual Translation",
    translation_status="Completed",
    speech_provider="Browser Web Speech API",
    urgency_reason="",
    original_urgency="",
    similar_complaints_count=0,
    citizen_name="Citizen",
    contact_info="",
    location="Not specified",
    latitude=None,
    longitude=None,
    location_source="Manual",
    user_id=None,
    status="Pending",
    db_path=None,
):
    """Insert a new complaint, initial history log, and admin notification."""
    if status not in VALID_STATUSES:
        status = "Pending"
    if urgency not in VALID_URGENCIES:
        urgency = "Medium"
    orig_urg = original_urgency if original_urgency in VALID_URGENCIES else urgency

    citizen_clean = (citizen_name or "").strip() or "Anonymous Citizen"
    contact_clean = (contact_info or "").strip()
    location_clean = (location or "").strip() or "Not specified"
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    conn = get_connection(db_path)
    try:
        cursor = conn.execute(
            """
            INSERT INTO complaints (
                complaint_id, user_id, citizen_name, contact_info, location,
                latitude, longitude, location_source,
                original_language, original_text, english_translation,
                translation_source, translation_status, speech_provider,
                category, original_urgency, urgency, similar_complaints_count,
                urgency_reason, assigned_department,
                status, admin_remarks, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "TEMP",
                user_id,
                citizen_clean,
                contact_clean,
                location_clean,
                latitude,
                longitude,
                location_source,
                original_language,
                original_text,
                english_translation,
                translation_source,
                translation_status,
                speech_provider,
                category,
                orig_urg,
                urgency,
                int(similar_complaints_count or 0),
                urgency_reason,
                assigned_department,
                status,
                "",
                now_str,
                now_str,
            ),
        )
        row_id = cursor.lastrowid
        complaint_id = f"CMP-{1000 + row_id}"
        conn.execute(
            "UPDATE complaints SET complaint_id = ? WHERE id = ?",
            (complaint_id, row_id),
        )

        # Record initial registration in complaint_history
        conn.execute(
            """
            INSERT INTO complaint_history (
                complaint_id, action_type, previous_status, new_status,
                previous_category, new_category,
                previous_urgency, new_urgency, previous_department, new_department,
                admin_remarks, changed_by, changed_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                complaint_id,
                "Complaint Registered",
                "New",
                status,
                "",
                category,
                "",
                urgency,
                "",
                assigned_department,
                f"Submitted via {speech_provider}; translated via {translation_source}.",
                citizen_clean,
                now_str,
            ),
        )

        # Generate real persistent admin/receiver notification
        problem_summary, notif_message = _build_notification_message(
            citizen_clean,
            category,
            assigned_department,
            location_clean,
            urgency,
            english_translation,
            original_text,
        )
        conn.execute(
            """
            INSERT INTO notifications (
                complaint_id, title, citizen_name, original_language,
                category, department, location, urgency,
                problem_summary, message, is_read, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                complaint_id,
                "NEW COMPLAINT RECEIVED",
                citizen_clean,
                original_language,
                category,
                assigned_department,
                location_clean,
                urgency,
                problem_summary,
                notif_message,
                0,
                now_str,
            ),
        )

        conn.commit()
        saved_row = conn.execute(
            "SELECT * FROM complaints WHERE id = ?", (row_id,)
        ).fetchone()
        return _row_to_dict(saved_row)
    finally:
        conn.close()


def get_complaints(
    category=None,
    urgency=None,
    department=None,
    location=None,
    status=None,
    date_filter=None,
    search=None,
    user_id=None,
    sort_order="newest",
    limit=None,
    db_path=None,
):
    """Fetch complaints with optional citizen scope, filters, and sort order."""
    query = "SELECT * FROM complaints WHERE 1=1"
    params = []

    if user_id is not None:
        query += " AND user_id = ?"
        params.append(user_id)

    if category and category != "All":
        query += " AND category = ?"
        params.append(category)

    if urgency and urgency != "All":
        query += " AND urgency = ?"
        params.append(urgency)

    if department and department != "All":
        query += " AND assigned_department = ?"
        params.append(department)

    if location and location != "All":
        query += " AND LOWER(location) = LOWER(?)"
        params.append(location.strip())

    if status and status != "All":
        query += " AND status = ?"
        params.append(status)

    if date_filter:
        query += " AND created_at LIKE ?"
        params.append(f"{date_filter.strip()}%")

    if search and search.strip():
        like_term = f"%{search.strip()}%"
        query += (
            " AND (complaint_id LIKE ? OR citizen_name LIKE ? "
            "OR original_text LIKE ? OR english_translation LIKE ? "
            "OR location LIKE ? OR assigned_department LIKE ?)"
        )
        params.extend([like_term] * 6)

    query += " ORDER BY id ASC" if sort_order == "oldest" else " ORDER BY id DESC"

    if limit and isinstance(limit, int) and limit > 0:
        query += " LIMIT ?"
        params.append(limit)

    conn = get_connection(db_path)
    try:
        rows = conn.execute(query, params).fetchall()
        return [_row_to_dict(row) for row in rows]
    finally:
        conn.close()


def get_complaint_by_id(complaint_id, db_path=None):
    """Fetch a single complete complaint by its unique complaint_id."""
    conn = get_connection(db_path)
    try:
        row = conn.execute(
            "SELECT * FROM complaints WHERE complaint_id = ?",
            (complaint_id.strip(),),
        ).fetchone()
        return _row_to_dict(row)
    finally:
        conn.close()


def get_complaint_history(complaint_id, db_path=None):
    """Fetch the full chronological action history for a complaint."""
    conn = get_connection(db_path)
    try:
        rows = conn.execute(
            """
            SELECT * FROM complaint_history
            WHERE complaint_id = ?
            ORDER BY history_id DESC
            """,
            (complaint_id.strip(),),
        ).fetchall()
        return [_row_to_dict(row) for row in rows]
    finally:
        conn.close()


def find_recent_duplicate_complaint(
    citizen_name, original_language, original_text, window_seconds=120, db_path=None
):
    """Return an existing complaint if an identical submission occurred recently."""
    citizen_clean = (citizen_name or "").strip() or "Anonymous Citizen"
    cutoff = (datetime.now() - timedelta(seconds=window_seconds)).strftime(
        "%Y-%m-%d %H:%M:%S"
    )
    conn = get_connection(db_path)
    try:
        row = conn.execute(
            """
            SELECT * FROM complaints
            WHERE citizen_name = ?
              AND original_language = ?
              AND original_text = ?
              AND created_at >= ?
            ORDER BY id DESC
            LIMIT 1
            """,
            (citizen_clean, original_language, original_text.strip(), cutoff),
        ).fetchone()
        return _row_to_dict(row)
    finally:
        conn.close()


def count_similar_complaints(category, location="", window_days=None, db_path=None):
    """
    Count distinct recent unresolved/submitted complaints in SQLite for the same
    category and locality within `window_days`, excluding duplicate texts.
    """
    if not category:
        return 0
    loc_clean = (location or "").strip()
    if not loc_clean or loc_clean.lower() == "not specified":
        return 0

    if window_days is None:
        window_days = get_classification_config()["window_days"]

    cutoff = (datetime.now() - timedelta(days=int(window_days))).strftime(
        "%Y-%m-%d %H:%M:%S"
    )
    conn = get_connection(db_path)
    try:
        # Count distinct complaint texts per locality/category within the time window
        # so duplicate spam does not artificially inflate local counts.
        return conn.execute(
            """
            SELECT COUNT(DISTINCT LOWER(TRIM(original_text))) FROM complaints
            WHERE category = ?
              AND LOWER(TRIM(location)) = LOWER(?)
              AND status IN ('Pending', 'In Progress')
              AND created_at >= ?
            """,
            (category, loc_clean, cutoff),
        ).fetchone()[0]
    finally:
        conn.close()


# ----------------------------------------------------------------------
# Citizen User Account Functions (Secure Salted Password Hashing)
# ----------------------------------------------------------------------

def _normalize_contact(contact_identifier):
    """Normalize an email or phone contact identifier cleanly."""
    cleaned = (contact_identifier or "").strip()
    if "@" in cleaned:
        return cleaned.lower(), cleaned.lower(), ""
    digits = "".join(ch for ch in cleaned if ch.isdigit() or ch == "+")
    return digits or cleaned.lower(), "", digits or cleaned


def create_user(
    full_name,
    contact_identifier,
    password,
    preferred_language="English",
    db_path=None,
):
    """Register a new citizen account with a securely hashed password."""
    name_clean = (full_name or "").strip()
    norm_id, email_val, phone_val = _normalize_contact(contact_identifier)
    if not name_clean:
        raise ValueError("Full name is required.")
    if not norm_id:
        raise ValueError("Email or phone number is required.")
    if not password or len(password) < 6:
        raise ValueError("Password must be at least 6 characters long.")

    password_hash = generate_password_hash(password)
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    conn = get_connection(db_path)
    try:
        existing = conn.execute(
            "SELECT user_id FROM users WHERE contact_identifier = ?", (norm_id,)
        ).fetchone()
        if existing:
            raise ValueError("An account with this email or phone number already exists.")

        cursor = conn.execute(
            """
            INSERT INTO users (
                full_name, contact_identifier, email, phone,
                password_hash, preferred_language, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                name_clean,
                norm_id,
                email_val,
                phone_val,
                password_hash,
                preferred_language,
                now_str,
            ),
        )
        conn.commit()
        user_id = cursor.lastrowid
        return get_user_by_id(user_id, db_path=db_path)
    finally:
        conn.close()


def authenticate_user(contact_identifier, password, db_path=None):
    """Verify citizen credentials and return safe user dict (without password_hash)."""
    norm_id, _, _ = _normalize_contact(contact_identifier)
    if not norm_id or not password:
        return None

    conn = get_connection(db_path)
    try:
        row = conn.execute(
            "SELECT * FROM users WHERE contact_identifier = ?", (norm_id,)
        ).fetchone()
        if not row or not check_password_hash(row["password_hash"], password):
            return None
        user_dict = _row_to_dict(row)
        user_dict.pop("password_hash", None)
        return user_dict
    finally:
        conn.close()


def get_user_by_id(user_id, db_path=None):
    """Fetch a citizen user by ID without exposing password_hash."""
    conn = get_connection(db_path)
    try:
        row = conn.execute(
            """
            SELECT user_id, full_name, contact_identifier, email, phone,
                   preferred_language, created_at
            FROM users
            WHERE user_id = ?
            """,
            (user_id,),
        ).fetchone()
        return _row_to_dict(row)
    finally:
        conn.close()


def reset_user_password(
    contact_identifier, full_name, preferred_language, new_password, db_path=None
):
    """Reset citizen password after verifying contact, full name, and preferred language."""
    norm_id, _, _ = _normalize_contact(contact_identifier)
    name_clean = (full_name or "").strip().lower()
    if not new_password or len(new_password) < 6:
        raise ValueError("New password must be at least 6 characters long.")

    conn = get_connection(db_path)
    try:
        row = conn.execute(
            "SELECT * FROM users WHERE contact_identifier = ?", (norm_id,)
        ).fetchone()
        if (
            not row
            or row["full_name"].strip().lower() != name_clean
            or row["preferred_language"] != preferred_language
        ):
            return False

        new_hash = generate_password_hash(new_password)
        conn.execute(
            "UPDATE users SET password_hash = ? WHERE user_id = ?",
            (new_hash, row["user_id"]),
        )
        conn.commit()
        return True
    finally:
        conn.close()


def update_complaint_admin_action(
    complaint_id,
    new_status=None,
    new_category=None,
    new_urgency=None,
    new_department=None,
    admin_remarks=None,
    changed_by="Admin",
    db_path=None,
):
    """
    Update complaint status, category, urgency, department, and/or admin remarks,
    and append a permanent record in `complaint_history`.
    """
    cid = complaint_id.strip()
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    conn = get_connection(db_path)
    try:
        existing = conn.execute(
            "SELECT * FROM complaints WHERE complaint_id = ?", (cid,)
        ).fetchone()
        if not existing:
            return None

        prev_status = existing["status"]
        prev_category = existing["category"]
        prev_urgency = existing["urgency"]
        prev_dept = existing["assigned_department"]
        prev_remarks = existing["admin_remarks"] or ""

        target_status = (new_status or prev_status).strip()
        target_category = (new_category or prev_category).strip()
        target_urgency = (new_urgency or prev_urgency).strip()
        target_dept = (new_department or prev_dept).strip()
        target_remarks = (
            admin_remarks.strip() if admin_remarks is not None else prev_remarks
        )

        if target_status not in VALID_STATUSES:
            raise ValueError(
                f"Invalid status '{target_status}'. Must be one of {VALID_STATUSES}."
            )
        if target_category not in VALID_CATEGORIES:
            raise ValueError(
                f"Invalid category '{target_category}'. Must be one of {VALID_CATEGORIES}."
            )
        if target_urgency not in VALID_URGENCIES:
            raise ValueError(
                f"Invalid urgency '{target_urgency}'. Must be one of {VALID_URGENCIES}."
            )
        if not target_dept:
            raise ValueError("Assigned department cannot be empty.")

        urgency_reason = existing["urgency_reason"] or ""
        if target_urgency != prev_urgency:
            urgency_reason = (
                f"Manually updated from {prev_urgency.upper()} to {target_urgency.upper()} "
                f"by {changed_by} at {now_str}."
            )

        conn.execute(
            """
            UPDATE complaints
            SET status = ?,
                category = ?,
                urgency = ?,
                urgency_reason = ?,
                assigned_department = ?,
                admin_remarks = ?,
                updated_at = ?
            WHERE complaint_id = ?
            """,
            (
                target_status,
                target_category,
                target_urgency,
                urgency_reason,
                target_dept,
                target_remarks,
                now_str,
                cid,
            ),
        )

        actions = []
        if target_status != prev_status:
            actions.append(f"Status: {prev_status} -> {target_status}")
        if target_category != prev_category:
            actions.append(f"Category: {prev_category} -> {target_category}")
        if target_urgency != prev_urgency:
            actions.append(f"Urgency: {prev_urgency} -> {target_urgency}")
        if target_dept != prev_dept:
            actions.append(f"Department: {prev_dept} -> {target_dept}")
        if admin_remarks is not None and admin_remarks.strip() and admin_remarks.strip() != prev_remarks:
            actions.append("Admin Remarks Updated")
        action_type = " | ".join(actions) if actions else "Admin Review"

        conn.execute(
            """
            INSERT INTO complaint_history (
                complaint_id, action_type, previous_status, new_status,
                previous_category, new_category,
                previous_urgency, new_urgency, previous_department, new_department,
                admin_remarks, changed_by, changed_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                cid,
                action_type,
                prev_status,
                target_status,
                prev_category,
                target_category,
                prev_urgency,
                target_urgency,
                prev_dept,
                target_dept,
                target_remarks,
                changed_by,
                now_str,
            ),
        )

        conn.commit()
        updated_row = conn.execute(
            "SELECT * FROM complaints WHERE complaint_id = ?", (cid,)
        ).fetchone()
        return _row_to_dict(updated_row)
    finally:
        conn.close()


def update_complaint_status(complaint_id, new_status, admin_remarks=None, db_path=None):
    """Convenience wrapper to update complaint status with history logging."""
    return update_complaint_admin_action(
        complaint_id=complaint_id,
        new_status=new_status,
        admin_remarks=admin_remarks,
        db_path=db_path,
    )


def get_notifications(unread_only=False, limit=50, db_path=None):
    """Fetch stored notifications ordered newest first."""
    query = "SELECT * FROM notifications"
    params = []
    if unread_only:
        query += " WHERE is_read = 0"
    query += " ORDER BY notification_id DESC LIMIT ?"
    params.append(limit)

    conn = get_connection(db_path)
    try:
        rows = conn.execute(query, params).fetchall()
        return [_row_to_dict(row) for row in rows]
    finally:
        conn.close()


def get_unread_notification_count(db_path=None):
    """Return total unread notification count."""
    conn = get_connection(db_path)
    try:
        return conn.execute(
            "SELECT COUNT(*) FROM notifications WHERE is_read = 0"
        ).fetchone()[0]
    finally:
        conn.close()


def mark_notification_read(notification_id, db_path=None):
    """Mark a single notification as read."""
    conn = get_connection(db_path)
    try:
        cursor = conn.execute(
            "UPDATE notifications SET is_read = 1 WHERE notification_id = ?",
            (notification_id,),
        )
        conn.commit()
        return cursor.rowcount > 0
    finally:
        conn.close()


def mark_all_notifications_read(db_path=None):
    """Mark all unread notifications as read."""
    conn = get_connection(db_path)
    try:
        cursor = conn.execute("UPDATE notifications SET is_read = 1 WHERE is_read = 0")
        conn.commit()
        return cursor.rowcount
    finally:
        conn.close()


def get_recent_admin_actions(limit=6, db_path=None):
    """Fetch the latest admin actions from complaint_history."""
    conn = get_connection(db_path)
    try:
        rows = conn.execute(
            """
            SELECT h.*, c.citizen_name, c.assigned_department
            FROM complaint_history h
            LEFT JOIN complaints c ON c.complaint_id = h.complaint_id
            WHERE h.action_type != 'Complaint Registered'
            ORDER BY h.history_id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [_row_to_dict(row) for row in rows]
    finally:
        conn.close()


def get_dashboard_stats(db_path=None):
    """Return summary counts, department-wise counts, and latest admin actions."""
    conn = get_connection(db_path)
    try:
        total = conn.execute("SELECT COUNT(*) FROM complaints").fetchone()[0]
        high_priority = conn.execute(
            "SELECT COUNT(*) FROM complaints WHERE urgency = 'High'"
        ).fetchone()[0]
        medium_priority = conn.execute(
            "SELECT COUNT(*) FROM complaints WHERE urgency = 'Medium'"
        ).fetchone()[0]
        low_priority = conn.execute(
            "SELECT COUNT(*) FROM complaints WHERE urgency = 'Low'"
        ).fetchone()[0]
        pending = conn.execute(
            "SELECT COUNT(*) FROM complaints WHERE status = 'Pending'"
        ).fetchone()[0]
        in_progress = conn.execute(
            "SELECT COUNT(*) FROM complaints WHERE status = 'In Progress'"
        ).fetchone()[0]
        resolved = conn.execute(
            "SELECT COUNT(*) FROM complaints WHERE status = 'Resolved'"
        ).fetchone()[0]
        rejected = conn.execute(
            "SELECT COUNT(*) FROM complaints WHERE status = 'Rejected'"
        ).fetchone()[0]
        unread_notifications = conn.execute(
            "SELECT COUNT(*) FROM notifications WHERE is_read = 0"
        ).fetchone()[0]

        dept_rows = conn.execute(
            """
            SELECT assigned_department AS department,
                   COUNT(*) AS total,
                   SUM(CASE WHEN status IN ('Pending', 'In Progress') THEN 1 ELSE 0 END) AS active
            FROM complaints
            GROUP BY assigned_department
            ORDER BY total DESC, department ASC
            """
        ).fetchall()
        department_counts = [_row_to_dict(r) for r in dept_rows]

        loc_rows = conn.execute(
            """
            SELECT location AS locality,
                   COUNT(*) AS total,
                   SUM(CASE WHEN status IN ('Pending', 'In Progress') THEN 1 ELSE 0 END) AS active
            FROM complaints
            WHERE LOWER(TRIM(location)) != 'not specified' AND TRIM(location) != ''
            GROUP BY LOWER(TRIM(location))
            ORDER BY total DESC, locality ASC
            LIMIT 10
            """
        ).fetchall()
        locality_counts = [_row_to_dict(r) for r in loc_rows]

        window_days = get_classification_config()["window_days"]
        cutoff = (datetime.now() - timedelta(days=int(window_days))).strftime(
            "%Y-%m-%d %H:%M:%S"
        )
        rep_rows = conn.execute(
            """
            SELECT category,
                   MAX(location) AS locality,
                   COUNT(DISTINCT LOWER(TRIM(original_text))) AS count
            FROM complaints
            WHERE LOWER(TRIM(location)) != 'not specified'
              AND TRIM(location) != ''
              AND created_at >= ?
            GROUP BY category, LOWER(TRIM(location))
            HAVING COUNT(DISTINCT LOWER(TRIM(original_text))) >= 2
            ORDER BY count DESC
            LIMIT 8
            """,
            (cutoff,),
        ).fetchall()
        repeated_areas = [_row_to_dict(r) for r in rep_rows]

        distinct_loc_rows = conn.execute(
            """
            SELECT DISTINCT location FROM complaints
            WHERE TRIM(location) != '' AND LOWER(TRIM(location)) != 'not specified'
            ORDER BY location ASC
            """
        ).fetchall()
        distinct_locations = [r["location"] for r in distinct_loc_rows]

        return {
            "total": total,
            "high_priority": high_priority,
            "medium_priority": medium_priority,
            "low_priority": low_priority,
            "pending": pending,
            "in_progress": in_progress,
            "resolved": resolved,
            "rejected": rejected,
            "unread_notifications": unread_notifications,
            "department_counts": department_counts,
            "locality_counts": locality_counts,
            "repeated_areas": repeated_areas,
            "distinct_locations": distinct_locations,
            "window_days": window_days,
        }
    finally:
        conn.close()
