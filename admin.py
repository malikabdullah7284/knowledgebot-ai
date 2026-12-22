"""
admin.py — Step 7: usage limits and admin monitoring (feature 11).

Limits protect the platform from abuse (too many projects, documents
or questions). The actual limit values live in config.py; this file
checks them and collects the numbers for the admin panel.
"""
import time

import config
from database import db


def daily_message_limit_reached(project_id):
    """True if this chatbot already answered its daily question limit."""
    conn = db()
    day_ago = time.time() - 86400  # 24 hours ago
    used = conn.execute(
        "SELECT COUNT(*) c FROM messages m JOIN conversations cv ON cv.id=m.conversation_id "
        "WHERE cv.project_id=? AND m.role='user' AND m.created>?",
        (project_id, day_ago)).fetchone()["c"]
    conn.close()
    return used >= config.MAX_MSGS_DAY


def limits_summary():
    """The limits shown to the user on the dashboard."""
    return {"projects": config.MAX_PROJECTS,
            "docs_per_project": config.MAX_DOCS,
            "messages_per_project_day": config.MAX_MSGS_DAY}


def admin_stats():
    """Platform-wide counts + user list for the admin monitoring panel."""
    conn = db()
    stats = {
        "users": conn.execute("SELECT COUNT(*) c FROM users").fetchone()["c"],
        "projects": conn.execute("SELECT COUNT(*) c FROM projects").fetchone()["c"],
        "documents": conn.execute("SELECT COUNT(*) c FROM documents").fetchone()["c"],
        "chunks": conn.execute("SELECT COUNT(*) c FROM chunks").fetchone()["c"],
        "conversations": conn.execute("SELECT COUNT(*) c FROM conversations").fetchone()["c"],
        "messages": conn.execute("SELECT COUNT(*) c FROM messages").fetchone()["c"],
        "llm": {"provider": config.LLM_PROVIDER, "model": config.LLM_MODEL,
                "base_url": config.LLM_BASE_URL, "configured": bool(config.LLM_API_KEY)},
        "user_list": [dict(r) for r in conn.execute(
            "SELECT u.email, u.is_admin, u.created, COUNT(p.id) AS projects FROM users u "
            "LEFT JOIN projects p ON p.user_id=u.id GROUP BY u.id ORDER BY u.created").fetchall()],
    }
    conn.close()
    return stats
