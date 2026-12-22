"""
projects.py — Step 4: chatbot projects (features 2, 3 and 7).

One "project" = one chatbot. Each project belongs to one user and has
its own documents, so knowledge never mixes between chatbots (feature 3).
Each project also gets a unique widget key like "kb_abc123..." which is
used later to embed the chatbot on a website (feature 7, see widget.py).
"""
import secrets
import time

import config
from database import db


def project_dict(conn, p):
    """Turn a project row into a dictionary, adding document/message counts."""
    docs = conn.execute("SELECT COUNT(*) c FROM documents WHERE project_id=?", (p["id"],)).fetchone()["c"]
    chunks = conn.execute("SELECT COUNT(*) c FROM chunks WHERE project_id=?", (p["id"],)).fetchone()["c"]
    msgs = conn.execute(
        "SELECT COUNT(*) c FROM messages m JOIN conversations cv ON cv.id=m.conversation_id "
        "WHERE cv.project_id=?", (p["id"],)).fetchone()["c"]
    return {"id": p["id"], "name": p["name"], "description": p["description"],
            "widget_key": p["widget_key"], "created": p["created"],
            "documents": docs, "chunks": chunks, "messages": msgs}


def list_projects(user_id):
    """All projects of one user, newest first (the dashboard grid)."""
    conn = db()
    rows = conn.execute(
        "SELECT * FROM projects WHERE user_id=? ORDER BY created DESC", (user_id,)).fetchall()
    out = [project_dict(conn, r) for r in rows]
    conn.close()
    return out


def create_project(user_id, name, description):
    """Create a chatbot project with a fresh widget key.

    Returns (project, error, status).
    """
    name = str(name).strip()
    if not name:
        return None, "Project name is required", 400
    conn = db()
    count = conn.execute("SELECT COUNT(*) c FROM projects WHERE user_id=?", (user_id,)).fetchone()["c"]
    if count >= config.MAX_PROJECTS:
        conn.close()
        return None, f"Project limit reached ({config.MAX_PROJECTS} per user)", 403
    key = "kb_" + secrets.token_urlsafe(18)
    cur = conn.execute(
        "INSERT INTO projects(user_id,name,description,widget_key,created) VALUES(?,?,?,?,?)",
        (user_id, name, str(description)[:300], key, time.time()))
    row = conn.execute("SELECT * FROM projects WHERE id=?", (cur.lastrowid,)).fetchone()
    out = project_dict(conn, row)
    conn.commit()
    conn.close()
    return out, None, 200


def get_owned_project(user_id, project_id):
    """Get a project only if it belongs to this user. Otherwise None.

    This one check is what keeps every user's chatbots private.
    """
    conn = db()
    row = conn.execute("SELECT * FROM projects WHERE id=? AND user_id=?",
                       (project_id, user_id)).fetchone()
    conn.close()
    return dict(row) if row else None


def get_project_by_widget_key(widget_key):
    """Find a project by its public widget key (used by the website widget)."""
    conn = db()
    row = conn.execute("SELECT * FROM projects WHERE widget_key=?", (widget_key,)).fetchone()
    conn.close()
    return dict(row) if row else None


def delete_project(project_id):
    """Delete a project and everything inside it, in safe order."""
    conn = db()
    conn.execute("DELETE FROM messages WHERE conversation_id IN "
                 "(SELECT id FROM conversations WHERE project_id=?)", (project_id,))
    conn.execute("DELETE FROM conversations WHERE project_id=?", (project_id,))
    conn.execute("DELETE FROM chunks WHERE project_id=?", (project_id,))
    conn.execute("DELETE FROM documents WHERE project_id=?", (project_id,))
    conn.execute("DELETE FROM projects WHERE id=?", (project_id,))
    conn.commit()
    conn.close()
