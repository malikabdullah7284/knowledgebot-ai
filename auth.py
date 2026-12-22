"""
auth.py — Step 3: user accounts (feature 1: login and registration).

How it works, in simple words:
- When a user registers, we never save the real password.
  We save a scrambled version of it (a "hash") plus a random "salt".
- When the user logs in, we scramble the typed password the same way
  and compare. If both scrambles match, the password was correct.
- After login, the user gets a random token. The browser sends this
  token with every request, so the server knows who is asking.
"""
import hashlib
import hmac
import secrets
import time

import config
from database import db


def hash_pw(password, salt):
    """Scramble a password together with its salt. One-way: cannot be undone."""
    return hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 120_000).hex()


def user_from_token(token):
    """Find the logged-in user for a token. Returns None if not logged in."""
    if not token:
        return None
    conn = db()
    row = conn.execute(
        "SELECT u.* FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token=?",
        (token,)).fetchone()
    conn.close()
    return dict(row) if row else None


def _new_session(conn, user_id):
    """Create a fresh login token for a user and save it."""
    token = secrets.token_urlsafe(32)
    conn.execute("INSERT INTO sessions(token,user_id,created) VALUES(?,?,?)",
                 (token, user_id, time.time()))
    return token


def register(email, password):
    """Create a new account.

    Returns (result, error, status). On success error is None.
    The very first user becomes admin, and so does config.ADMIN_EMAIL.
    """
    email = str(email).strip().lower()
    password = str(password)
    if "@" not in email or len(password) < 6:
        return None, "Enter a valid email and a password of at least 6 characters", 400

    conn = db()
    if conn.execute("SELECT id FROM users WHERE email=?", (email,)).fetchone():
        conn.close()
        return None, "Account already exists. Please log in.", 400

    first_user = conn.execute("SELECT COUNT(*) c FROM users").fetchone()["c"] == 0
    is_admin = 1 if (first_user or (config.ADMIN_EMAIL and email == config.ADMIN_EMAIL)) else 0

    salt = secrets.token_hex(16)
    cur = conn.execute(
        "INSERT INTO users(email,salt,passhash,is_admin,created) VALUES(?,?,?,?,?)",
        (email, salt, hash_pw(password, salt), is_admin, time.time()))
    token = _new_session(conn, cur.lastrowid)
    conn.commit()
    conn.close()
    return {"token": token, "email": email, "is_admin": bool(is_admin)}, None, 200


def login(email, password):
    """Check email + password. Returns (result, error, status)."""
    email = str(email).strip().lower()
    conn = db()
    user = conn.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
    if not user or not hmac.compare_digest(hash_pw(str(password), user["salt"]), user["passhash"]):
        conn.close()
        return None, "Invalid email or password", 401
    token = _new_session(conn, user["id"])
    conn.commit()
    conn.close()
    return {"token": token, "email": email, "is_admin": bool(user["is_admin"])}, None, 200
