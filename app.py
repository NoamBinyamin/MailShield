
import os
import re

from email import policy
from email.parser import BytesHeaderParser
from flask import (
    Flask, g, got_request_exception, render_template, request, redirect, url_for
)
from flask.logging import default_handler
from pathlib import Path
from tempfile import TemporaryDirectory
from werkzeug.exceptions import HTTPException, RequestEntityTooLarge

from main import scan_file, scan_gmail_message
from history_manager import HistoryManager

from uuid import uuid4
from time import perf_counter
from logger import log_event

# Gmail support is optional: the app still works without the Google libraries
try:
    from google.auth.exceptions import RefreshError
    from gmail_client import GmailClient
except ImportError:
    GmailClient = None
    RefreshError = None

app = Flask(__name__)

# All app logs go through log_event as JSON. Flask's own text logger is muted
# so unhandled errors are not printed twice (log_unhandled_exception covers them)
app.logger.removeHandler(default_handler)
app.logger.disabled = True

# Upload limit; the browser checks the same size first (MAX_BYTES in app.js)
MAX_UPLOAD_MB = 5
app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_MB * 1024 * 1024

ALLOWED_EXTENSIONS = {".txt", ".html", ".eml"}

# Number of recent inbox emails offered for scanning
GMAIL_INBOX_SIZE = 10

# Gmail message ids are short URL-safe strings
GMAIL_ID_PATTERN = re.compile(r"[A-Za-z0-9_-]{1,64}")

history_manager = HistoryManager()

# Database failures (SQLite locally, PostgreSQL on AWS) and file errors
DB_ERRORS = (OSError, *HistoryManager.ERRORS)

# Gmail sign-in opens a browser on the machine running the app, which
# only works locally. The servers set ENABLE_GMAIL=false to hide it.
GMAIL_ENABLED = os.environ.get("ENABLE_GMAIL", "true").lower() == "true"

gmail = GmailClient() if GmailClient and GMAIL_ENABLED else None

# Not written to the request log: static files (CSS, JS), and health checks,
# which the load balancer calls every few seconds
UNLOGGED_ENDPOINTS = {"static", "health", "database_health"}

# Health responses must always be fresh, never served from a cache
NO_STORE = {"Cache-Control": "no-store"}

# Title and message of the error page, by HTTP status
ERROR_PAGES = {
    400: ("Bad request", "The request could not be understood."),
    404: ("Page not found", "The page you're looking for doesn't exist."),
    405: ("Method not allowed", "This address doesn't accept that kind of request."),
    413: ("File too large", f"Email files can be up to {MAX_UPLOAD_MB} MB."),
    500: ("Something went wrong", "MailShield hit an unexpected error. Try again in a moment."),
}


# ==============================
# HEALTH CHECKS
# ==============================

@app.get("/health")
def health():

    # Liveness: the Flask process is running and answering requests.
    # This is the path the load balancer's target group should check.
    return {"status": "healthy"}, 200, NO_STORE


@app.get("/health/db")
def database_health():

    # Readiness: the app can also read its history database
    try:
        history_manager.check_connection()

    except DB_ERRORS as exc:
        log_event(
            "database_health_failed",
            level="ERROR",
            exc=exc
        )
        # No error details in the response: the endpoint is public
        return (
            {"status": "unhealthy", "checks": {"database": "failed"}},
            503,
            NO_STORE
        )

    return {"status": "healthy", "checks": {"database": "ok"}}, 200, NO_STORE


# ==============================
# REQUEST LOGGING
# ==============================

@app.before_request
def start_request():

    if request.endpoint in UNLOGGED_ENDPOINTS:
        return

    # Generate a unique request identifier
    g.request_id = uuid4().hex

    # Record the request start time
    g.start_time = perf_counter()

    log_event(
        "request_started",
        request_id=g.request_id,
        method=request.method,
        endpoint=request.endpoint
    )


@app.after_request
def finish_request(response):

    if request.endpoint in UNLOGGED_ENDPOINTS:
        return response

    # Calculate request duration
    duration = round(
        (perf_counter() - g.start_time) * 1000, 2
    )

    status = response.status_code

    # Determine the log severity
    if status >= 500:
        level = "ERROR"
    elif status >= 400:
        level = "WARNING"
    else:
        level = "INFO"

    fields = {}

    # Lets monitoring separate bad input (client) from app failures (server)
    if status >= 400:
        fields["error_category"] = error_category(status)

    log_event(
        "request_completed",
        level=level,
        request_id=g.request_id,
        method=request.method,
        endpoint=request.endpoint,
        status_code=status,
        duration_ms=duration,
        **fields
    )

    response.headers["X-Request-ID"] = g.request_id

    return response


@got_request_exception.connect_via(app)
def log_unhandled_exception(sender, exception, **extra):

    # Errors no route handled; Flask then returns a 500 page
    log_event(
        "unhandled_exception",
        level="ERROR",
        exc=exception,
        request_id=g.get("request_id"),
        method=request.method,
        endpoint=request.endpoint
    )


# ==============================
# HTTP ERRORS
# ==============================

@app.errorhandler(HTTPException)
def handle_http_error(error):

    # Covers 404, 405, 413 and the 500 Flask raises for unhandled errors.
    # The status code stays the real one, so the load balancer and
    # monitoring count it correctly; finish_request logs every one of them
    # (4xx as WARNING, 5xx as ERROR).
    if error.code is None or error.code < 400:
        return error

    status = error.code
    title, message = ERROR_PAGES.get(
        status, (error.name, "The request could not be completed.")
    )

    # Health checks and API clients are read by machines: answer in JSON
    if wants_json():
        return {
            "status": "error",
            "code": status,
            "error": title,
            "error_category": error_category(status)
        }, status

    # Standalone page: it doesn't read the database, so it still renders
    # when the error came from the database itself
    return render_template(
        "error.html",
        status=status,
        title=title,
        message=message,
        request_id=g.get("request_id")
    ), status


@app.errorhandler(RequestEntityTooLarge)
def handle_file_too_large(error):

    # Flask raises this before the route runs, when the request body is
    # over MAX_CONTENT_LENGTH. It is bad input, not an app failure.
    log_event(
        "upload_rejected",
        level="WARNING",
        request_id=g.get("request_id"),
        reason="file_too_large",
        error_category="client",
        content_length=request.content_length,
        max_bytes=app.config["MAX_CONTENT_LENGTH"]
    )

    message = (
        f"This file is larger than {MAX_UPLOAD_MB} MB. "
        "Choose a smaller email file."
    )

    if wants_json():
        return {
            "status": "error",
            "code": 413,
            "error": "file_too_large",
            "error_category": "client",
            "message": message,
            "max_bytes": app.config["MAX_CONTENT_LENGTH"]
        }, 413

    try:
        # Back on the upload page, with the reason next to the form
        return render_index(error=message, status=413)

    except Exception as exc:

        # The page needs the history; if that fails, use the plain error page
        log_event(
            "error_page_failed",
            level="ERROR",
            exc=exc,
            request_id=g.get("request_id")
        )
        return handle_http_error(error)


# ==============================
# PAGES
# ==============================

@app.route("/", methods=["GET", "POST"])
def index():

    scan = None
    error = None

    # Errors shown on the page still get a matching HTTP status
    status = 200

    if request.method == "POST":

        uploaded_file = request.files.get("email")

        if not uploaded_file or not uploaded_file.filename:
            error = "Please select a file."
            status = 400

        else:

            extension = Path(uploaded_file.filename).suffix.lower()

            if extension not in ALLOWED_EXTENSIONS:
                error = "Unsupported file type."
                status = 400

            else:

                result = None

                try:

                    # Save the file temporarily
                    with TemporaryDirectory() as directory:

                        path = Path(directory) / f"email{extension}"
                        uploaded_file.save(path)

                        # Run the existing detection engine
                        log_event(
                            "scan_started",
                            request_id=g.request_id,
                            source="file",
                            file_type=extension
                        )

                        scan_start = perf_counter()

                        result = scan_file(path)

                        log_scan_completed(result, scan_start, "file")

                # "as exc", not "as error": Python deletes the "as" name
                # after the block, which would also delete the message below
                except Exception as exc:
                    log_event(
                        "scan_failed",
                        level="ERROR",
                        exc=exc,
                        request_id=g.request_id,
                        source="file",
                        file_type=extension
                    )

                    error = "Unable to scan this file."

                    # The file was received but couldn't be processed
                    status = 422

                if result is not None:

                    try:

                        # Save the scan, then redirect so that refreshing
                        # the page does not submit the file again
                        record = history_manager.save_scan(
                            uploaded_file.filename, result
                        )
                        return redirect(url_for("index", scan=record["id"]))

                    except DB_ERRORS as exc:

                        # Still show the result if history can't be saved
                        log_event(
                            "history_save_failed",
                            level="ERROR",
                            exc=exc,
                            request_id=g.request_id
                        )
                        scan = history_manager.create_record(
                            uploaded_file.filename, result
                        )

    else:

        # Show a saved scan
        scan_id = request.args.get("scan")

        if scan_id:
            scan = history_manager.get_scan(scan_id)

            if scan is None:
                error = "This scan is no longer in the history."
                status = 404

    return render_index(scan=scan, error=error, status=status)


# ==============================
# GMAIL
# ==============================

@app.post("/gmail/connect")
def gmail_connect():

    if gmail is None:
        return render_index(source="gmail")

    if not GmailClient.CREDENTIALS_FILE.exists():
        return render_index(
            source="gmail",
            gmail_error=(
                "credentials.json is missing. Download the OAuth client "
                "file from Google Cloud Console and place it next to app.py."
            )
        )

    try:

        # Opens Google sign-in in the browser and waits for it to finish
        gmail.connect()

    except Exception as exc:
        log_event(
            "gmail_connect_failed",
            level="ERROR",
            exc=exc,
            request_id=g.request_id
        )
        # Google didn't complete the sign-in: an upstream failure
        return render_index(
            source="gmail",
            gmail_error="Couldn't connect to Gmail. Try again.",
            status=502
        )

    return redirect(url_for("index", source="gmail"))


@app.post("/gmail/scan")
def gmail_scan():

    message_id = request.form.get("message_id", "")

    if gmail is None or not GMAIL_ID_PATTERN.fullmatch(message_id):
        return render_index(
            source="gmail", gmail_error="Invalid email.", status=400
        )

    if not GmailClient.TOKEN_FILE.exists():
        return render_index(
            source="gmail", gmail_error="Connect Gmail first.", status=401
        )

    try:

        ensure_gmail_connected()

        # Download the original message and run the detection engine
        raw_email = gmail.get_email(message_id)

        log_event(
            "scan_started",
            request_id=g.request_id,
            source="gmail"
        )

        scan_start = perf_counter()
        result = scan_gmail_message(raw_email)

        log_scan_completed(result, scan_start, "gmail")

    except RefreshError as exc:
        log_event(
            "gmail_session_expired",
            level="WARNING",
            exc=exc,
            request_id=g.request_id
        )
        disconnect_gmail()
        return render_index(
            source="gmail",
            gmail_error="Your Gmail session expired. Connect again.",
            status=401
        )

    except Exception as exc:
        log_event(
            "scan_failed",
            level="ERROR",
            exc=exc,
            request_id=g.request_id,
            source="gmail"
        )
        # Usually Gmail itself failed to return the message
        return render_index(
            source="gmail",
            gmail_error="Couldn't scan this email. Try again.",
            status=502
        )

    subject = get_subject(raw_email)

    try:

        # Same redirect-after-scan as file uploads
        record = history_manager.save_scan(subject, result, source="gmail")
        return redirect(url_for("index", scan=record["id"], source="gmail"))

    except DB_ERRORS as exc:
        log_event(
            "history_save_failed",
            level="ERROR",
            exc=exc,
            request_id=g.request_id
        )
        scan = history_manager.create_record(subject, result, source="gmail")
        return render_index(scan=scan, source="gmail")


@app.post("/gmail/disconnect")
def gmail_disconnect():

    if gmail is not None:
        disconnect_gmail()

    return redirect(url_for("index", source="gmail"))


# ==============================
# HELPERS
# ==============================

def render_index(
    scan=None, error=None, source=None, gmail_error=None, status=200
):

    # Which input panel is open: file upload or Gmail
    source = source or request.args.get("source", "file")

    if source not in ("file", "gmail") or not GMAIL_ENABLED:
        source = "file"

    return render_template(
        "index.html",
        scan=scan,
        error=error,
        source=source,
        gmail_enabled=GMAIL_ENABLED,
        gmail=load_gmail_state(gmail_error) if source == "gmail" else None,
        history=history_manager.get_history()
    ), status


def load_gmail_state(error=None) -> dict:

    state = {
        "available": gmail is not None,
        "connected": False,
        "emails": [],
        "error": error
    }

    # Not installed, or not connected yet
    if gmail is None or not GmailClient.TOKEN_FILE.exists():
        return state

    try:
        ensure_gmail_connected()
        state["emails"] = gmail.get_emails(limit=GMAIL_INBOX_SIZE)
        state["connected"] = True

    except RefreshError as exc:
        log_event(
            "gmail_session_expired",
            level="WARNING",
            exc=exc,
            request_id=g.request_id
        )
        disconnect_gmail()
        state["error"] = error or "Your Gmail session expired. Connect again."

    except Exception as exc:
        log_event(
            "gmail_inbox_failed",
            level="ERROR",
            exc=exc,
            request_id=g.request_id
        )
        state["connected"] = True
        state["error"] = error or "Couldn't load your inbox. Try again."

    return state


def error_category(status: int) -> str:

    # 4xx: the request was invalid (bad input, unknown page, file too large)
    # 5xx: something failed on our side or upstream; needs attention
    return "client" if status < 500 else "server"


def wants_json() -> bool:

    # Health checks, and clients that ask for JSON over HTML
    if request.path.startswith("/health"):
        return True

    accept = request.accept_mimetypes
    return accept["application/json"] > accept["text/html"]


def log_scan_completed(result, scan_start: float, source: str):

    log_event(
        "scan_completed",
        request_id=g.request_id,
        source=source,
        duration_ms=round((perf_counter() - scan_start) * 1000, 2),
        checks=len(result.evaluated_checks),
        findings=sum(
            bool(check.result.matches)
            for check in result.evaluated_checks
        )
    )


def ensure_gmail_connected():

    # Reuse the saved token; connect() refreshes it if needed
    if gmail.service is None:
        gmail.connect()


def disconnect_gmail():

    # Forget the saved token so the next connection asks again
    GmailClient.TOKEN_FILE.unlink(missing_ok=True)
    gmail.service = None


def get_subject(raw_email: bytes) -> str:

    try:
        headers = BytesHeaderParser(policy=policy.default).parsebytes(raw_email)
        subject = " ".join(str(headers.get("Subject", "")).split())
    except Exception:
        subject = ""

    return subject or "(no subject)"


if __name__ == "__main__":

    # Local default: only this computer can connect. On EC2 the load
    # balancer must reach the app, so set HOST=0.0.0.0 there
    app.run(
        host=os.environ.get("HOST", "127.0.0.1"),
        port=int(os.environ.get("PORT", "5000"))
    )
