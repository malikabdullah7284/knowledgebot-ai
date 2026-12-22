"""
routes.py — Step 10: HTTP routing only.

This file contains NO business logic. It only:
1. Receives a web request (URL + method),
2. Calls the right function from auth.py / projects.py / documents.py /
   chatbot.py / admin.py / widget.py,
3. Sends the result back as JSON (or as a file for the dashboard).

Reading order tip: follow one URL from top to bottom, then jump to the
module it calls. That is the whole app, one feature at a time.

URL map:
    GET  /                                  dashboard page
    GET  /static/...                        dashboard CSS / JavaScript
    GET  /health                            is the server alive?
    GET  /widget.js                         chat bubble for other websites
    POST /api/register, /api/login          accounts            (auth.py)
    GET  /api/me                            who am I + limits   (admin.py)
    GET|POST /api/projects                  list / create bots  (projects.py)
    DELETE   /api/projects/{id}             delete a bot
    GET|POST /api/projects/{id}/documents   list / upload files (documents.py)
    POST /api/projects/{id}/chat            test chat           (chatbot.py)
    GET  /api/projects/{id}/conversations   live monitoring     (chatbot.py)
    GET  /api/admin/stats                   admin panel         (admin.py)
    GET  /api/widget/{key}/info             public: bot name    (widget.py)
    POST /api/widget/{key}/chat             public: visitor chat
"""
import base64
import json
import os
import re
import secrets
from http.server import BaseHTTPRequestHandler
from urllib.parse import urlparse

import admin
import auth
import chatbot
import config
import documents
import projects
import widget

# Static files the browser may load, and their content types.
STATIC_FILES = {
    "/static/style.css": ("style.css", "text/css; charset=utf-8"),
    "/static/dashboard.js": ("dashboard.js", "application/javascript; charset=utf-8"),
}


class Handler(BaseHTTPRequestHandler):
    """Handles every incoming HTTP request. One method per HTTP verb."""

    def log_message(self, fmt, *args):
        pass  # keep the terminal quiet

    # ---------- small helpers for sending replies ----------

    def send_json(self, obj, status=200, cors=False):
        body = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        if cors:  # public widget endpoints must work from other websites
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("Access-Control-Allow-Methods", "GET,POST,OPTIONS")
        self.end_headers()
        self.wfile.write(body)

    def send_text(self, text, ctype="text/html; charset=utf-8", status=200, cors=False):
        body = text.encode()
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        if cors:
            self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def send_static(self, filename, ctype):
        with open(os.path.join(config.STATIC_DIR, filename), encoding="utf-8") as f:
            self.send_text(f.read(), ctype)

    def body_json(self):
        """Read the JSON body the browser sent with a POST request."""
        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length) if length else b"{}"
        return json.loads(raw.decode() or "{}")

    def auth_user(self):
        """The logged-in user for this request, or None."""
        token = self.headers.get("Authorization", "").replace("Bearer ", "").strip()
        return auth.user_from_token(token)

    def owned_project(self, project_id):
        """Project owned by the logged-in user.

        Sends the error reply itself and returns None when the user is
        not logged in or the project is not theirs.
        """
        user = self.auth_user()
        if not user:
            self.send_json({"error": "Not logged in"}, 401)
            return None
        project = projects.get_owned_project(user["id"], project_id)
        if not project:
            self.send_json({"error": "Project not found"}, 404)
            return None
        return project

    def do_OPTIONS(self):
        self.send_json({}, cors=True)

    # ---------- GET requests ----------

    def do_GET(self):
        path = urlparse(self.path).path
        try:
            if path in ("/", "/index.html"):
                return self.send_static("dashboard.html", "text/html; charset=utf-8")
            if path in STATIC_FILES:
                filename, ctype = STATIC_FILES[path]
                return self.send_static(filename, ctype)
            if path == "/health":
                return self.send_json({
                    "status": "ok",
                    "llm_provider": config.LLM_PROVIDER if config.LLM_API_KEY
                                    else "extractive (no API key)"})
            if path == "/widget.js":
                return self.send_text(widget.widget_js(), "application/javascript", cors=True)

            # Public: the widget asks for the chatbot's name.
            m = re.match(r"^/api/widget/([\w\-]+)/info$", path)
            if m:
                project = projects.get_project_by_widget_key(m.group(1))
                if not project:
                    return self.send_json({"error": "Invalid widget key"}, 404, cors=True)
                return self.send_json(
                    {"name": project["name"], "description": project["description"]}, cors=True)

            if path == "/api/me":
                user = self.auth_user()
                if not user:
                    return self.send_json({"error": "Not logged in"}, 401)
                return self.send_json({"email": user["email"],
                                       "is_admin": bool(user["is_admin"]),
                                       "limits": admin.limits_summary()})

            if path == "/api/projects":
                user = self.auth_user()
                if not user:
                    return self.send_json({"error": "Not logged in"}, 401)
                return self.send_json({"projects": projects.list_projects(user["id"])})

            m = re.match(r"^/api/projects/(\d+)/documents$", path)
            if m:
                project = self.owned_project(int(m.group(1)))
                if not project:
                    return
                return self.send_json({"documents": documents.list_documents(project["id"])})

            m = re.match(r"^/api/projects/(\d+)/conversations$", path)
            if m:
                project = self.owned_project(int(m.group(1)))
                if not project:
                    return
                return self.send_json(
                    {"conversations": chatbot.list_conversations(project["id"])})

            m = re.match(r"^/api/projects/(\d+)/conversations/(\d+)$", path)
            if m:
                project = self.owned_project(int(m.group(1)))
                if not project:
                    return
                return self.send_json(
                    {"messages": chatbot.conversation_messages(int(m.group(2)))})

            if path == "/api/admin/stats":
                user = self.auth_user()
                if not user or not user["is_admin"]:
                    return self.send_json({"error": "Admin only"}, 403)
                return self.send_json(admin.admin_stats())

            return self.send_json({"error": "Not found"}, 404)
        except Exception as e:
            return self.send_json({"error": str(e)}, 500)

    # ---------- POST requests ----------

    def do_POST(self):
        path = urlparse(self.path).path
        try:
            data = self.body_json()

            if path == "/api/register":
                result, error, status = auth.register(data.get("email", ""),
                                                      data.get("password", ""))
                if error:
                    return self.send_json({"error": error}, status)
                return self.send_json(result)

            if path == "/api/login":
                result, error, status = auth.login(data.get("email", ""),
                                                   data.get("password", ""))
                if error:
                    return self.send_json({"error": error}, status)
                return self.send_json(result)

            if path == "/api/projects":
                user = self.auth_user()
                if not user:
                    return self.send_json({"error": "Not logged in"}, 401)
                project, error, status = projects.create_project(
                    user["id"], data.get("name", ""), data.get("description", ""))
                if error:
                    return self.send_json({"error": error}, status)
                return self.send_json({"project": project})

            m = re.match(r"^/api/projects/(\d+)/documents$", path)
            if m:
                project = self.owned_project(int(m.group(1)))
                if not project:
                    return
                filename = str(data.get("filename", "document.txt"))
                try:
                    raw = base64.b64decode(data.get("content_base64", ""))
                except Exception:
                    return self.send_json({"error": "Invalid file data"}, 400)
                document, error, status = documents.upload_document(
                    project["id"], filename, raw)
                if error:
                    return self.send_json({"error": error}, status)
                return self.send_json({"document": document})

            # Owner testing the chatbot from the dashboard.
            m = re.match(r"^/api/projects/(\d+)/chat$", path)
            if m:
                project = self.owned_project(int(m.group(1)))
                if not project:
                    return
                question = str(data.get("question", "")).strip()
                if not question:
                    return self.send_json({"error": "Question is required"}, 400)
                try:
                    answer, citations, conv_id = chatbot.answer_question(
                        project, question,
                        str(data.get("session_id") or "dashboard-test"), "dashboard")
                except PermissionError as e:
                    return self.send_json({"error": str(e)}, 429)
                return self.send_json({"answer": answer, "citations": citations,
                                       "conversation_id": conv_id})

            # Public: a visitor chatting through the embedded widget.
            m = re.match(r"^/api/widget/([\w\-]+)/chat$", path)
            if m:
                project = projects.get_project_by_widget_key(m.group(1))
                if not project:
                    return self.send_json({"error": "Invalid widget key"}, 404, cors=True)
                question = str(data.get("question", "")).strip()
                if not question:
                    return self.send_json({"error": "Question is required"}, 400, cors=True)
                session = str(data.get("session_id") or secrets.token_urlsafe(8))[:80]
                try:
                    answer, citations, conv_id = chatbot.answer_question(
                        project, question, session, "widget")
                except PermissionError as e:
                    return self.send_json({"error": str(e)}, 429, cors=True)
                return self.send_json({"answer": answer, "citations": citations,
                                       "session_id": session}, cors=True)

            return self.send_json({"error": "Not found"}, 404)
        except Exception as e:
            return self.send_json({"error": str(e)}, 500)

    # ---------- DELETE requests ----------

    def do_DELETE(self):
        path = urlparse(self.path).path
        m = re.match(r"^/api/projects/(\d+)$", path)
        if m:
            project = self.owned_project(int(m.group(1)))
            if not project:
                return
            projects.delete_project(project["id"])
            return self.send_json({"deleted": True})
        return self.send_json({"error": "Not found"}, 404)
