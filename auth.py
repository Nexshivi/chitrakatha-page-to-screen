"""Accounts: email and password, Google sign-in, and password reset."""
import os
import smtplib
import sqlite3
import threading
import time
from collections import defaultdict
from email.message import EmailMessage

from flask import Blueprint, current_app, jsonify, request, session
from google.auth.exceptions import GoogleAuthError
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token
from itsdangerous import BadData, URLSafeTimedSerializer
from werkzeug.security import check_password_hash, generate_password_hash

import db

bp = Blueprint("auth", __name__, url_prefix="/api/auth")
RESET_MINUTES = 30
_DUMMY_HASH = generate_password_hash("not-a-real-password")  # keeps unknown-email logins equally slow
_attempts = defaultdict(list)


class Problem(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def too_many(key, limit, window):
    """Record an attempt and say whether this key is over its limit."""
    now = time.time()
    recent = [t for t in _attempts[key] if now - t < window]
    _attempts[key] = [*recent, now]
    return len(recent) >= limit


def current_user():
    uid = session.get("uid")
    found = db.rows("SELECT * FROM users WHERE id = ?", uid) if uid else []
    # A password reset bumps session_version, which signs out every older session.
    if found and found[0]["session_version"] == session.get("v", 0):
        return found[0]
    return None


def is_admin(user):
    admins = {e.strip().lower() for e in os.getenv("ADMIN_EMAILS", "").split(",") if e.strip()}
    # "verified" matters: otherwise anyone could register using a moderator's address.
    return bool(user and user["verified"]) and user["email"].lower() in admins


def start_session(user):
    session.clear()
    session.permanent = True
    session["uid"], session["v"] = user["id"], user["session_version"]


def _data():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise Problem("Invalid request.")
    return data


def _email(data):
    email = str(data.get("email") or "").strip().lower()
    local, _, domain = email.partition("@")
    if len(email) > 254 or not local or "." not in domain or any(c.isspace() or c in ",;<>" for c in email):
        raise Problem("Enter a valid email address.")
    return email


def _new_password(data):
    password = data.get("password")
    if not isinstance(password, str) or not 8 <= len(password) <= 128:
        raise Problem("Use a password of 8 to 128 characters.")
    return password


def _by_email(email):
    found = db.rows("SELECT * FROM users WHERE lower(email) = ?", email)
    return found[0] if found else None


@bp.post("/register")
def register():
    data = _data()
    email, password = _email(data), _new_password(data)
    if too_many(("register", request.remote_addr), 10, 3600):
        raise Problem("Too many new accounts from this connection. Try again later.", 429)
    taken = Problem("An account with this email already exists. Log in or reset your password.", 409)
    if _by_email(email):
        raise taken
    name = str(data.get("name") or "").strip()[:40] or "Reader"
    try:
        db.run("INSERT INTO users (name, email, password_hash) VALUES (?,?,?)",
               name, email, generate_password_hash(password))
    except sqlite3.IntegrityError:
        raise taken from None
    start_session(_by_email(email))
    return jsonify(ok=True)


@bp.post("/login")
def login():
    data = _data()
    email, password = _email(data), str(data.get("password") or "")[:128]
    key = ("login", request.remote_addr, email)
    recent = [t for t in _attempts[key] if time.time() - t < 900]
    if len(recent) >= 5:
        raise Problem("Too many failed attempts. Wait 15 minutes or reset your password.", 429)
    user = _by_email(email)
    stored = (user or {}).get("password_hash")
    if not check_password_hash(stored or _DUMMY_HASH, password) or not stored:
        _attempts[key] = [*recent, time.time()]
        raise Problem("Wrong email or password.", 401)
    _attempts.pop(key, None)
    start_session(user)
    return jsonify(ok=True)


@bp.post("/logout")
def logout():
    session.clear()
    return jsonify(ok=True)


def _serializer():
    return URLSafeTimedSerializer(current_app.secret_key, salt="password-reset")


def _send_reset(logger, email, link):
    host = os.getenv("SMTP_HOST")
    if not host:
        if os.getenv("HTTPS") == "1":
            logger.error("Password reset requested, but SMTP is not configured.")
        else:  # local testing only
            print(f"\nPassword reset link for {email} (valid {RESET_MINUTES} minutes):\n{link}\n", flush=True)
        return
    message = EmailMessage()
    message["Subject"] = "Reset your Chitrakatha password"
    message["From"] = os.getenv("MAIL_FROM") or os.getenv("SMTP_USER")
    message["To"] = email
    message.set_content(f"Choose a new password here (valid {RESET_MINUTES} minutes):\n{link}\n\n"
                        "If you did not ask for this, ignore this email.")
    try:
        port = int(os.getenv("SMTP_PORT", "587"))
        server = smtplib.SMTP_SSL if port == 465 else smtplib.SMTP
        with server(host, port, timeout=15) as smtp:
            if port != 465:
                smtp.starttls()
            if os.getenv("SMTP_USER"):
                smtp.login(os.environ["SMTP_USER"], os.getenv("SMTP_PASSWORD", ""))
            smtp.send_message(message)
    except (OSError, smtplib.SMTPException) as err:
        logger.error("Could not send reset email (%s)", type(err).__name__)


@bp.post("/forgot")
def forgot():
    email = _email(_data())
    user = _by_email(email)
    if user and not too_many(("forgot", email), 3, 3600):
        token = _serializer().dumps([user["id"], user["session_version"]])
        # APP_URL is fixed in settings; trusting the request's Host header would let links be hijacked.
        base = os.getenv("APP_URL") or f"http://localhost:{os.getenv('PORT', '3000')}"
        link = f"{base.rstrip('/')}/#/reset?token={token}"
        threading.Thread(target=_send_reset, args=(current_app.logger, email, link), daemon=True).start()
    return jsonify(ok=True)  # same answer whether or not the account exists


@bp.post("/reset")
def reset():
    data = _data()
    password = _new_password(data)
    expired = Problem("This reset link is invalid or has expired. Request a new one.")
    try:
        uid, version = _serializer().loads(str(data.get("token") or ""), max_age=RESET_MINUTES * 60)
    except (BadData, ValueError, TypeError):
        raise expired from None
    # The version check makes each link work only once.
    changed = db.run("""UPDATE users SET password_hash=?, verified=1, session_version=session_version+1
                        WHERE id=? AND session_version=?""", generate_password_hash(password), uid, version)
    if not changed:
        raise expired
    session.clear()
    return jsonify(ok=True)


@bp.post("/google")
def google_sign_in():
    client_id = os.getenv("GOOGLE_CLIENT_ID")
    if not client_id:
        raise Problem("Google sign-in is not set up yet.", 503)
    try:
        info = id_token.verify_oauth2_token(str(_data().get("credential", "")),
                                            google_requests.Request(), client_id)
    except (ValueError, GoogleAuthError):
        raise Problem("Google sign-in failed. Please try again.", 401) from None
    if not info.get("email_verified"):
        raise Problem("Your Google email is not verified.", 403)
    email = info["email"].lower()
    found = db.rows("SELECT * FROM users WHERE google_sub = ?", info["sub"])
    if not found:
        existing = _by_email(email)
        if existing:
            # Link only when Google is the authority for the address (Gmail or Workspace).
            if existing["google_sub"] or not (email.endswith("@gmail.com") or info.get("hd")):
                raise Problem("This email already has an account. Log in with your password.", 409)
            if existing["verified"]:
                db.run("UPDATE users SET google_sub=? WHERE id=?", info["sub"], existing["id"])
            else:  # nobody proved ownership of that password account, so retire its password
                db.run("""UPDATE users SET google_sub=?, password_hash=NULL, verified=1,
                          session_version=session_version+1 WHERE id=?""", info["sub"], existing["id"])
        else:
            name = str(info.get("given_name") or info.get("name") or "Reader")[:40]
            db.run("INSERT INTO users (google_sub, name, email, verified) VALUES (?,?,?,1)",
                   info["sub"], name, email)
        found = db.rows("SELECT * FROM users WHERE google_sub = ?", info["sub"])
    start_session(found[0])
    return jsonify(ok=True)
