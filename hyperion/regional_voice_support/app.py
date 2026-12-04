"""
Main Flask application for VoiceSeva (HYPERION) – Smart Public Complaint
Management System.

Integrates:
- Google Cloud Translation API (English translation)
- Browser Web Speech API + MediaRecorder API + Manual Fallback
- Rule-based Category, Urgency (with reason), and Department Classification
- Persistent SQLite Complaints, Notifications, and Action History
- Session-based Admin Authentication & Authorization
"""

from functools import wraps
import hmac
import logging
import os

from dotenv import load_dotenv
from flask import (
    Flask,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from classifier import classify_complaint
from database import (
    VALID_CATEGORIES,
    VALID_DEPARTMENTS,
    VALID_STATUSES,
    VALID_URGENCIES,
    authenticate_user,
    count_similar_complaints,
    create_complaint,
    create_user,
    find_recent_duplicate_complaint,
    get_complaint_by_id,
    get_complaint_history,
    get_complaints,
    get_dashboard_stats,
    get_notifications,
    get_recent_admin_actions,
    get_unread_notification_count,
    get_user_by_id,
    init_db,
    mark_all_notifications_read,
    mark_notification_read,
    reset_user_password,
    update_complaint_admin_action,
)
from translator import (
    SUPPORTED_LANGUAGES,
    get_provider_status,
    translate_to_english,
)

CONFIRMATION_MESSAGES = {
    "Kannada": "ನಿಮ್ಮ ದೂರು ಯಶಸ್ವಿಯಾಗಿ ನೋಂದಾಯಿಸಲಾಗಿದೆ.",
    "Telugu": "మీ ఫిర్యాదు విజయవంతంగా నమోదు చేయబడింది.",
    "Tamil": "உங்கள் புகார் வெற்றிகரமாக பதிவு செய்யப்பட்டது.",
    "Hindi": "आपकी शिकायत सफलतापूर्वक दर्ज कर ली गई है।",
    "English": "Your complaint has been successfully registered.",
}

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)


def create_app(db_path=None, seed_samples=True):
    """Create and configure the Flask application."""
    app = Flask(__name__)
    app.config["DB_PATH"] = db_path
    app.config["MAX_CONTENT_LENGTH"] = 25 * 1024 * 1024  # 25 MB upload limit
    app.secret_key = (
        os.getenv("FLASK_SECRET_KEY") or "dev-only-change-flask-secret-key"
    )

    init_db(db_path=db_path, seed_samples=seed_samples)

    # ------------------------------------------------------------------
    # Authentication Helper
    # ------------------------------------------------------------------

    def is_admin_authenticated():
        return bool(session.get("admin_authenticated"))

    def is_citizen_authenticated():
        return bool(session.get("citizen_user_id"))

    def get_current_citizen():
        uid = session.get("citizen_user_id")
        if not uid:
            return None
        return get_user_by_id(uid, db_path=app.config["DB_PATH"])

    def admin_required(view_func):
        @wraps(view_func)
        def wrapped(*args, **kwargs):
            if not is_admin_authenticated():
                if request.path.startswith("/api/"):
                    return jsonify(
                        {"error": "Admin authentication required. Please log in."}
                    ), 401
                return redirect(url_for("admin_login", next=request.path))
            return view_func(*args, **kwargs)

        return wrapped

    def citizen_required(view_func):
        @wraps(view_func)
        def wrapped(*args, **kwargs):
            if not is_citizen_authenticated():
                if request.path.startswith("/api/"):
                    return jsonify(
                        {"error": "Citizen login required."}
                    ), 401
                return redirect(url_for("citizen_login", next=request.path))
            return view_func(*args, **kwargs)

        return wrapped

    # ------------------------------------------------------------------
    # Citizen & Auth Page Routes
    # ------------------------------------------------------------------

    @app.route("/")
    def home():
        stats = get_dashboard_stats(db_path=app.config["DB_PATH"])
        return render_template(
            "index.html",
            languages=SUPPORTED_LANGUAGES,
            stats=stats,
            providers=get_provider_status(),
            is_admin=is_admin_authenticated(),
            citizen_user=get_current_citizen(),
        )

    @app.route("/complaint")
    def complaint_page():
        return render_template(
            "complaint.html",
            languages=SUPPORTED_LANGUAGES,
            providers=get_provider_status(),
            is_admin=is_admin_authenticated(),
            citizen_user=get_current_citizen(),
        )

    @app.route("/citizen/register", methods=["GET", "POST"])
    def citizen_register():
        error = None
        if is_citizen_authenticated() and request.method == "GET":
            return redirect(url_for("citizen_dashboard"))

        if request.method == "POST":
            full_name = (request.form.get("full_name") or "").strip()
            contact = (request.form.get("contact") or "").strip()
            password = request.form.get("password") or ""
            preferred_language = (request.form.get("preferred_language") or "English").strip()

            if preferred_language not in SUPPORTED_LANGUAGES:
                preferred_language = "English"

            try:
                user = create_user(
                    full_name=full_name,
                    contact_identifier=contact,
                    password=password,
                    preferred_language=preferred_language,
                    db_path=app.config["DB_PATH"],
                )
                session["citizen_user_id"] = user["user_id"]
                session["citizen_name"] = user["full_name"]
                return redirect(url_for("citizen_dashboard"))
            except ValueError as exc:
                error = str(exc)

        return render_template(
            "citizen_register.html",
            languages=SUPPORTED_LANGUAGES,
            error=error,
            is_admin=is_admin_authenticated(),
            citizen_user=get_current_citizen(),
        )

    @app.route("/citizen/login", methods=["GET", "POST"])
    def citizen_login():
        error = None
        notice = request.args.get("notice")
        next_url = request.args.get("next") or request.form.get("next") or "/citizen/dashboard"
        if not next_url.startswith("/"):
            next_url = "/citizen/dashboard"

        if is_citizen_authenticated() and request.method == "GET":
            return redirect(next_url)

        if request.method == "POST":
            contact = (request.form.get("contact") or "").strip()
            password = request.form.get("password") or ""
            user = authenticate_user(contact, password, db_path=app.config["DB_PATH"])
            if user:
                session["citizen_user_id"] = user["user_id"]
                session["citizen_name"] = user["full_name"]
                return redirect(next_url)
            error = "Invalid email/phone number or password."

        return render_template(
            "citizen_login.html",
            error=error,
            notice=notice,
            next_url=next_url,
            is_admin=is_admin_authenticated(),
            citizen_user=get_current_citizen(),
        )

    @app.route("/citizen/forgot-password", methods=["GET", "POST"])
    def citizen_forgot_password():
        error = None
        if request.method == "POST":
            contact = (request.form.get("contact") or "").strip()
            full_name = (request.form.get("full_name") or "").strip()
            preferred_language = (request.form.get("preferred_language") or "English").strip()
            new_password = request.form.get("new_password") or ""

            try:
                ok = reset_user_password(
                    contact_identifier=contact,
                    full_name=full_name,
                    preferred_language=preferred_language,
                    new_password=new_password,
                    db_path=app.config["DB_PATH"],
                )
                if ok:
                    return redirect(
                        url_for(
                            "citizen_login",
                            notice="Password reset successful. Please sign in with your new password.",
                        )
                    )
                error = "Account details did not match our records. Please check your name, contact, and preferred language."
            except ValueError as exc:
                error = str(exc)

        return render_template(
            "citizen_forgot_password.html",
            languages=SUPPORTED_LANGUAGES,
            error=error,
            is_admin=is_admin_authenticated(),
            citizen_user=get_current_citizen(),
        )

    @app.route("/citizen/logout", methods=["POST", "GET"])
    def citizen_logout():
        session.pop("citizen_user_id", None)
        session.pop("citizen_name", None)
        return redirect(url_for("home"))

    @app.route("/citizen/dashboard")
    @citizen_required
    def citizen_dashboard():
        user = get_current_citizen()
        if not user:
            session.pop("citizen_user_id", None)
            return redirect(url_for("citizen_login"))

        my_complaints = get_complaints(
            user_id=user["user_id"], db_path=app.config["DB_PATH"]
        )
        return render_template(
            "citizen_dashboard.html",
            citizen_user=user,
            complaints=my_complaints,
            is_admin=is_admin_authenticated(),
        )

    @app.route("/citizen/complaints/<complaint_id>")
    @citizen_required
    def citizen_complaint_details(complaint_id):
        user = get_current_citizen()
        complaint = get_complaint_by_id(
            complaint_id, db_path=app.config["DB_PATH"]
        )
        if not complaint:
            return render_template(
                "citizen_complaint_details.html",
                citizen_user=user,
                complaint=None,
                history=[],
                error_msg=f"Complaint '{complaint_id}' was not found.",
                is_admin=is_admin_authenticated(),
            ), 404

        if complaint.get("user_id") != user["user_id"]:
            return render_template(
                "citizen_complaint_details.html",
                citizen_user=user,
                complaint=None,
                history=[],
                error_msg="Access denied: You can only view your own submitted complaints.",
                is_admin=is_admin_authenticated(),
            ), 403

        history = get_complaint_history(
            complaint_id, db_path=app.config["DB_PATH"]
        )
        return render_template(
            "citizen_complaint_details.html",
            citizen_user=user,
            complaint=complaint,
            history=history,
            error_msg=None,
            is_admin=is_admin_authenticated(),
        )

    @app.route("/admin/login", methods=["GET", "POST"])
    def admin_login():
        error = None
        next_url = request.args.get("next") or request.form.get("next") or "/dashboard"
        if not next_url.startswith("/"):
            next_url = "/dashboard"

        if is_admin_authenticated() and request.method == "GET":
            return redirect(next_url)

        if request.method == "POST":
            username = (request.form.get("username") or "").strip()
            password = request.form.get("password") or ""

            expected_user = (os.getenv("ADMIN_USERNAME") or "admin").strip()
            expected_pass = os.getenv("ADMIN_PASSWORD") or "hyperion-admin"

            user_ok = hmac.compare_digest(username, expected_user)
            pass_ok = hmac.compare_digest(password, expected_pass)

            if user_ok and pass_ok:
                session["admin_authenticated"] = True
                session["admin_username"] = expected_user
                return redirect(next_url)

            error = "Invalid admin username or password."

        return render_template(
            "login.html",
            error=error,
            next_url=next_url,
            is_admin=is_admin_authenticated(),
        )

    @app.route("/admin/logout", methods=["POST", "GET"])
    def admin_logout():
        session.pop("admin_authenticated", None)
        session.pop("admin_username", None)
        return redirect(url_for("home"))

    # ------------------------------------------------------------------
    # Admin Page Routes (Authenticated)
    # ------------------------------------------------------------------

    @app.route("/dashboard")
    @admin_required
    def dashboard_page():
        stats = get_dashboard_stats(db_path=app.config["DB_PATH"])
        recent_complaints = get_complaints(limit=5, db_path=app.config["DB_PATH"])
        recent_actions = get_recent_admin_actions(limit=6, db_path=app.config["DB_PATH"])
        return render_template(
            "dashboard.html",
            stats=stats,
            recent_complaints=recent_complaints,
            recent_actions=recent_actions,
            categories=VALID_CATEGORIES,
            statuses=VALID_STATUSES,
            urgencies=VALID_URGENCIES,
            departments=VALID_DEPARTMENTS,
            admin_user=session.get("admin_username", "Admin"),
            is_admin=True,
        )

    @app.route("/details/<complaint_id>")
    @admin_required
    def details_page(complaint_id):
        complaint = get_complaint_by_id(
            complaint_id, db_path=app.config["DB_PATH"]
        )
        if not complaint:
            return render_template(
                "details.html",
                complaint=None,
                history=[],
                classification=None,
                categories=VALID_CATEGORIES,
                statuses=VALID_STATUSES,
                urgencies=VALID_URGENCIES,
                departments=VALID_DEPARTMENTS,
                requested_id=complaint_id,
                is_admin=True,
            ), 404

        history = get_complaint_history(
            complaint_id, db_path=app.config["DB_PATH"]
        )
        classification = classify_complaint(
            complaint["english_translation"],
            complaint["original_text"],
            translation_available=bool((complaint["english_translation"] or "").strip()),
            location=complaint.get("location", ""),
        )
        return render_template(
            "details.html",
            complaint=complaint,
            history=history,
            classification=classification,
            categories=VALID_CATEGORIES,
            statuses=VALID_STATUSES,
            urgencies=VALID_URGENCIES,
            departments=VALID_DEPARTMENTS,
            admin_user=session.get("admin_username", "Admin"),
            is_admin=True,
        )

    # ------------------------------------------------------------------
    # Public Citizen APIs
    # ------------------------------------------------------------------

    @app.route("/api/providers", methods=["GET"])
    def api_providers():
        return jsonify({"providers": get_provider_status()}), 200

    @app.route("/api/translate", methods=["POST"])
    def api_translate():
        data = request.get_json(silent=True) or {}
        text = (data.get("text") or "").strip()
        language = (data.get("language") or "").strip()

        if not text:
            return jsonify({"error": "Complaint text is required for translation."}), 400
        if language not in SUPPORTED_LANGUAGES:
            return jsonify({"error": "Please select a valid supported language."}), 400

        result = translate_to_english(text, language)
        return jsonify(result), 200

    @app.route("/api/classify", methods=["POST"])
    def api_classify():
        data = request.get_json(silent=True) or {}
        english_text = (data.get("english_text") or "").strip()
        original_text = (data.get("original_text") or "").strip()
        location = (data.get("location") or "").strip()
        translation_available = bool(english_text)

        if not english_text and not original_text:
            return jsonify({"error": "Text is required to classify a complaint."}), 400

        tentative = classify_complaint(
            english_text,
            original_text,
            translation_available=translation_available,
            location=location,
        )
        similar_count = count_similar_complaints(
            tentative["category"], location, db_path=app.config["DB_PATH"]
        )
        result = classify_complaint(
            english_text,
            original_text,
            translation_available=translation_available,
            location=location,
            previous_similar_count=similar_count,
        )
        return jsonify(result), 200

    @app.route("/api/complaints", methods=["POST"])
    def api_create_complaint():
        data = request.get_json(silent=True) or {}
        language = (data.get("language") or "").strip()
        original_text = (data.get("original_text") or "").strip()
        english_translation = (data.get("english_translation") or "").strip()
        translation_source = (
            data.get("translation_source") or "Manual Translation"
        ).strip()
        translation_status = (
            data.get("translation_status") or ""
        ).strip()
        speech_provider = (
            data.get("speech_provider") or "Browser Web Speech API"
        ).strip()
        citizen_name = (data.get("citizen_name") or "").strip() or "Anonymous Citizen"
        contact_info = (data.get("contact_info") or "").strip()
        location = (data.get("location") or "").strip() or "Not specified"

        if language not in SUPPORTED_LANGUAGES:
            return jsonify({"error": "Please select a valid language."}), 400
        if not original_text:
            return jsonify({"error": "Original complaint text cannot be empty."}), 400
        if len(original_text) > 10000:
            return jsonify(
                {"error": "Complaint text must be under 10,000 characters."}
            ), 400
        if len(citizen_name) > 120:
            return jsonify({"error": "Citizen name is too long."}), 400
        if len(contact_info) > 120:
            return jsonify({"error": "Contact info is too long."}), 400
        if len(location) > 200:
            return jsonify({"error": "Location is too long."}), 400

        # Optional GPS coordinates (only saved when citizen explicitly grants permission)
        latitude = None
        longitude = None
        location_source = "Manual"
        raw_lat = data.get("latitude")
        raw_lon = data.get("longitude")
        if raw_lat is not None and raw_lon is not None and raw_lat != "" and raw_lon != "":
            try:
                lat_val = float(raw_lat)
                lon_val = float(raw_lon)
                if -90.0 <= lat_val <= 90.0 and -180.0 <= lon_val <= 180.0:
                    latitude = round(lat_val, 6)
                    longitude = round(lon_val, 6)
                    location_source = "GPS"
            except (TypeError, ValueError):
                latitude = None
                longitude = None

        citizen_user_id = session.get("citizen_user_id")
        if citizen_user_id and citizen_name == "Anonymous Citizen":
            citizen_name = session.get("citizen_name") or citizen_name

        duplicate = find_recent_duplicate_complaint(
            citizen_name=citizen_name,
            original_language=language,
            original_text=original_text,
            db_path=app.config["DB_PATH"],
        )
        if duplicate:
            return jsonify(
                {
                    "error": (
                        f"Duplicate complaint prevented. This complaint was already submitted "
                        f"recently (Complaint ID: {duplicate['complaint_id']})."
                    ),
                    "duplicate_complaint_id": duplicate["complaint_id"],
                }
            ), 409

        translation_available = bool(english_translation)

        if not english_translation:
            tr_result = translate_to_english(original_text, language)
            if not tr_result["is_fallback"] and tr_result["translated_text"]:
                english_translation = tr_result["translated_text"]
                translation_source = tr_result["provider"]
                translation_status = tr_result.get("translation_status", "Completed")
                translation_available = True
            else:
                # Preserve original complaint even when automatic translation is unavailable
                english_translation = ""
                translation_source = tr_result.get("provider", "Manual Translation")
                translation_status = "Manual Required"
                translation_available = False
        else:
            if not translation_status:
                translation_status = (
                    "Manual Entered"
                    if "Manual" in translation_source
                    else "Completed"
                )

        tentative = classify_complaint(
            english_translation,
            original_text,
            translation_available=translation_available,
            location=location,
        )
        similar_count = count_similar_complaints(
            tentative["category"], location, db_path=app.config["DB_PATH"]
        )
        classification = classify_complaint(
            english_translation,
            original_text,
            translation_available=translation_available,
            location=location,
            previous_similar_count=similar_count,
        )

        record = create_complaint(
            original_language=language,
            original_text=original_text,
            english_translation=english_translation,
            category=classification["category"],
            urgency=classification["urgency"],
            assigned_department=classification["assigned_department"],
            translation_source=translation_source,
            translation_status=translation_status,
            speech_provider=speech_provider,
            urgency_reason=classification["urgency_reason"],
            original_urgency=classification["original_urgency"],
            similar_complaints_count=classification["similar_complaints_count"],
            citizen_name=citizen_name,
            contact_info=contact_info,
            location=location,
            latitude=latitude,
            longitude=longitude,
            location_source=location_source,
            user_id=citizen_user_id,
            db_path=app.config["DB_PATH"],
        )

        # Restrict exact coordinates from public API response; only authorized staff view them
        public_record = dict(record)
        public_record.pop("latitude", None)
        public_record.pop("longitude", None)

        localized_confirmation = CONFIRMATION_MESSAGES.get(
            language, CONFIRMATION_MESSAGES["English"]
        )
        status_url = (
            url_for("citizen_complaint_details", complaint_id=record["complaint_id"])
            if citizen_user_id
            else url_for("citizen_login")
        )

        return jsonify(
            {
                "message": "Complaint submitted successfully.",
                "confirmation_message": localized_confirmation,
                "status_url": status_url,
                "complaint": public_record,
                "classification": classification,
            }
        ), 201

    # ------------------------------------------------------------------
    # Admin REST APIs (Authenticated)
    # ------------------------------------------------------------------

    @app.route("/api/complaints", methods=["GET"])
    @admin_required
    def api_list_complaints():
        category = request.args.get("category")
        urgency = request.args.get("urgency")
        department = request.args.get("department")
        location = request.args.get("location")
        status = request.args.get("status")
        date_filter = request.args.get("date")
        search = request.args.get("search")
        sort_order = request.args.get("sort", "newest")
        limit_raw = request.args.get("limit")
        limit = int(limit_raw) if limit_raw and limit_raw.isdigit() else None

        items = get_complaints(
            category=category,
            urgency=urgency,
            department=department,
            location=location,
            status=status,
            date_filter=date_filter,
            search=search,
            sort_order=sort_order,
            limit=limit,
            db_path=app.config["DB_PATH"],
        )
        return jsonify({"complaints": items}), 200

    @app.route("/api/complaints/<complaint_id>", methods=["GET"])
    @admin_required
    def api_get_complaint(complaint_id):
        record = get_complaint_by_id(
            complaint_id, db_path=app.config["DB_PATH"]
        )
        if not record:
            return jsonify({"error": f"Complaint '{complaint_id}' not found."}), 404
        history = get_complaint_history(
            complaint_id, db_path=app.config["DB_PATH"]
        )
        return jsonify({"complaint": record, "history": history}), 200

    @app.route("/api/complaints/<complaint_id>/status", methods=["PATCH", "PUT"])
    @app.route("/api/complaints/<complaint_id>/action", methods=["PATCH", "PUT", "POST"])
    @admin_required
    def api_update_complaint_action(complaint_id):
        data = request.get_json(silent=True) or {}
        new_status = data.get("status")
        new_category = data.get("category")
        new_urgency = data.get("urgency")
        new_department = data.get("assigned_department")
        admin_remarks = data.get("admin_remarks")

        if new_status is not None and new_status.strip() not in VALID_STATUSES:
            return jsonify(
                {
                    "error": f"Invalid status '{new_status}'. Choose from: {', '.join(VALID_STATUSES)}."
                }
            ), 400
        if new_category is not None and new_category.strip() not in VALID_CATEGORIES:
            return jsonify(
                {
                    "error": f"Invalid category '{new_category}'. Choose from: {', '.join(VALID_CATEGORIES)}."
                }
            ), 400
        if new_urgency is not None and new_urgency.strip() not in VALID_URGENCIES:
            return jsonify(
                {
                    "error": f"Invalid urgency '{new_urgency}'. Choose from: {', '.join(VALID_URGENCIES)}."
                }
            ), 400
        if new_department is not None and not new_department.strip():
            return jsonify({"error": "Assigned department cannot be empty."}), 400

        try:
            updated = update_complaint_admin_action(
                complaint_id=complaint_id,
                new_status=new_status,
                new_category=new_category,
                new_urgency=new_urgency,
                new_department=new_department,
                admin_remarks=admin_remarks,
                changed_by=session.get("admin_username", "Admin"),
                db_path=app.config["DB_PATH"],
            )
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

        if not updated:
            return jsonify({"error": f"Complaint '{complaint_id}' not found."}), 404

        history = get_complaint_history(
            complaint_id, db_path=app.config["DB_PATH"]
        )
        return jsonify(
            {
                "message": f"Complaint {complaint_id} updated successfully (Status: {updated['status']}).",
                "complaint": updated,
                "history": history,
            }
        ), 200

    @app.route("/api/stats", methods=["GET"])
    @admin_required
    def api_stats():
        stats = get_dashboard_stats(db_path=app.config["DB_PATH"])
        recent_actions = get_recent_admin_actions(
            limit=6, db_path=app.config["DB_PATH"]
        )
        return jsonify({"stats": stats, "recent_actions": recent_actions}), 200

    @app.route("/api/notifications", methods=["GET"])
    @admin_required
    def api_notifications():
        unread_only = request.args.get("unread") == "1"
        notifications = get_notifications(
            unread_only=unread_only,
            limit=50,
            db_path=app.config["DB_PATH"],
        )
        unread_count = get_unread_notification_count(db_path=app.config["DB_PATH"])
        return jsonify(
            {
                "notifications": notifications,
                "unread_count": unread_count,
            }
        ), 200

    @app.route("/api/notifications/<int:notification_id>/read", methods=["POST", "PATCH"])
    @admin_required
    def api_mark_notification_read(notification_id):
        found = mark_notification_read(
            notification_id, db_path=app.config["DB_PATH"]
        )
        if not found:
            return jsonify({"error": "Notification not found."}), 404
        unread_count = get_unread_notification_count(db_path=app.config["DB_PATH"])
        return jsonify(
            {"message": "Notification marked as read.", "unread_count": unread_count}
        ), 200

    @app.route("/api/notifications/read-all", methods=["POST"])
    @admin_required
    def api_mark_all_notifications_read():
        updated_count = mark_all_notifications_read(db_path=app.config["DB_PATH"])
        return jsonify(
            {
                "message": f"Marked {updated_count} notifications as read.",
                "unread_count": 0,
            }
        ), 200

    @app.errorhandler(404)
    def not_found(error):
        if request.path.startswith("/api/"):
            return jsonify({"error": "Requested API endpoint was not found."}), 404
        return (
            render_template(
                "index.html",
                languages=SUPPORTED_LANGUAGES,
                stats=get_dashboard_stats(db_path=app.config["DB_PATH"]),
                providers=get_provider_status(),
                is_admin=is_admin_authenticated(),
                citizen_user=get_current_citizen(),
            ),
            404,
        )

    @app.errorhandler(500)
    def server_error(error):
        if request.path.startswith("/api/"):
            return jsonify({"error": "An internal server error occurred."}), 500
        return "Internal Server Error", 500

    return app


app = create_app()

if __name__ == "__main__":
    app.run(debug=True, host="127.0.0.1", port=5000)
