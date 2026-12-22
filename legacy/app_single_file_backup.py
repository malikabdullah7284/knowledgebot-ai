#!/usr/bin/env python3
"""
KnowledgeBot AI — Multi-Tenant RAG Chatbot Platform (MVP)

Zero-dependency Python 3 (stdlib only): http.server + sqlite3.
Run:  python3 app.py            -> http://localhost:8000

Optional LLM (any OpenAI-compatible provider):
  OPENAI_API_KEY=... OPENAI_BASE_URL=https://api.openai.com/v1 LLM_MODEL=gpt-4o-mini python3 app.py
Without a key, answers are extractive (built from retrieved document chunks).
"""
import base64, hashlib, hmac, json, math, os, re, secrets, sqlite3, time
import urllib.request, urllib.error, zlib
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

# ----------------------------- config -----------------------------
PORT = int(os.environ.get("PORT", "8000"))
HOST = os.environ.get("HOST", "0.0.0.0")
DB_PATH = os.environ.get("DB_PATH", os.path.join(os.path.dirname(os.path.abspath(__file__)), "knowledgebot.db"))
ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "").strip().lower()
MAX_PROJECTS = int(os.environ.get("MAX_PROJECTS_PER_USER", "5"))
MAX_DOCS = int(os.environ.get("MAX_DOCS_PER_PROJECT", "20"))
MAX_FILE_BYTES = int(os.environ.get("MAX_FILE_MB", "5")) * 1024 * 1024
MAX_MSGS_DAY = int(os.environ.get("MAX_MESSAGES_PER_PROJECT_DAY", "200"))
LLM_API_KEY = os.environ.get("OPENAI_API_KEY", "") or os.environ.get("LLM_API_KEY", "")
LLM_BASE_URL = (os.environ.get("OPENAI_BASE_URL", "") or os.environ.get("LLM_BASE_URL", "") or "https://api.openai.com/v1").rstrip("/")
LLM_MODEL = os.environ.get("LLM_MODEL", "gpt-4o-mini")
LLM_PROVIDER = os.environ.get("LLM_PROVIDER", "openai-compatible")

STOP = set("a an the is are was were be been being to of in on for and or with as at by from this that it its i you he she we they what which who whom how when where why can could should would do does did have has had not no yes if then than so such into about over under more most other some any each".split())

# ----------------------------- database -----------------------------
def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn

def init_db():
    conn = db()
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS users(
      id INTEGER PRIMARY KEY, email TEXT UNIQUE NOT NULL, salt TEXT NOT NULL,
      passhash TEXT NOT NULL, is_admin INTEGER NOT NULL DEFAULT 0, created REAL NOT NULL);
    CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, user_id INTEGER NOT NULL, created REAL NOT NULL);
    CREATE TABLE IF NOT EXISTS projects(
      id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
      name TEXT NOT NULL, description TEXT DEFAULT '', widget_key TEXT UNIQUE NOT NULL, created REAL NOT NULL);
    CREATE TABLE IF NOT EXISTS documents(
      id INTEGER PRIMARY KEY, project_id INTEGER NOT NULL REFERENCES projects(id),
      filename TEXT NOT NULL, size INTEGER NOT NULL, chunks INTEGER NOT NULL DEFAULT 0, created REAL NOT NULL);
    CREATE TABLE IF NOT EXISTS chunks(
      id INTEGER PRIMARY KEY, project_id INTEGER NOT NULL, document_id INTEGER NOT NULL,
      idx INTEGER NOT NULL, text TEXT NOT NULL, vector TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS conversations(
      id INTEGER PRIMARY KEY, project_id INTEGER NOT NULL, session_id TEXT NOT NULL,
      source TEXT NOT NULL DEFAULT 'widget', created REAL NOT NULL, updated REAL NOT NULL,
      UNIQUE(project_id, session_id));
    CREATE TABLE IF NOT EXISTS messages(
      id INTEGER PRIMARY KEY, conversation_id INTEGER NOT NULL REFERENCES conversations(id),
      role TEXT NOT NULL, content TEXT NOT NULL, citations TEXT DEFAULT '[]', created REAL NOT NULL);
    """)
    conn.commit(); conn.close()

# ----------------------------- auth helpers -----------------------------
def hash_pw(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 120_000).hex()

def user_from_token(token):
    if not token: return None
    conn = db()
    row = conn.execute("SELECT u.* FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token=?", (token,)).fetchone()
    conn.close()
    return dict(row) if row else None

# ----------------------------- text / embeddings (TF-IDF) -----------------------------
def tokenize(text):
    return [t for t in re.findall(r"[a-z0-9][a-z0-9\-']+", text.lower()) if t not in STOP and len(t) > 2]

def chunk_text(text, size=900, overlap=150):
    text = re.sub(r"\s+", " ", text).strip()
    if not text: return []
    chunks, start = [], 0
    while start < len(text):
        end = min(len(text), start + size)
        if end < len(text):
            cut = text.rfind(". ", start + size // 2, end)
            if cut > start: end = cut + 1
        chunks.append(text[start:end].strip())
        if end >= len(text): break
        start = max(start + 1, end - overlap)
    return [c for c in chunks if len(c) > 20]

def term_vector(text):
    """Stored 'embedding': sparse TF vector. Upgrade path: replace with
    dense embeddings (OpenAI text-embedding-3-small) + ChromaDB/pgvector."""
    counts = Counter(tokenize(text))
    total = sum(counts.values()) or 1
    return {t: c / total for t, c in counts.items()}

def search_chunks(project_id, query, top_k=4):
    conn = db()
    rows = conn.execute(
        "SELECT c.*, d.filename FROM chunks c JOIN documents d ON d.id=c.document_id WHERE c.project_id=?",
        (project_id,)).fetchall()
    conn.close()
    if not rows: return []
    vectors = [json.loads(r["vector"]) for r in rows]
    n = len(rows)
    df = Counter()
    for v in vectors:
        for t in v: df[t] += 1
    idf = {t: math.log((n + 1) / (c + 1)) + 1.0 for t, c in df.items()}
    qv = {t: tf * idf.get(t, math.log(n + 1) + 1.0) for t, tf in term_vector(query).items()}
    qnorm = math.sqrt(sum(v * v for v in qv.values())) or 1.0
    scored = []
    for row, vec in zip(rows, vectors):
        dot = sum(qv[t] * vec.get(t, 0) * idf.get(t, 1.0) for t in qv)
        dnorm = math.sqrt(sum((tf * idf.get(t, 1.0)) ** 2 for t, tf in vec.items())) or 1.0
        score = dot / (qnorm * dnorm)
        if score > 0.01:
            scored.append((score, row))
    scored.sort(key=lambda x: -x[0])
    return scored[:top_k]

# ----------------------------- PDF extraction (best effort) -----------------------------
def extract_pdf_text(data: bytes) -> str:
    texts = []
    for m in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", data, re.S):
        raw = m.group(1)
        try:
            raw = zlib.decompress(raw)
        except Exception:
            pass
        # (text) Tj  and  [(a) 10 (b)] TJ
        for s in re.findall(rb"\((?:\\.|[^\\()])*\)", raw):
            t = s[1:-1].decode("latin-1", "ignore")
            t = t.replace("\\(", "(").replace("\\)", ")").replace("\\\\", "\\")
            t = re.sub(r"\\[nrt]", " ", t)
            if t.strip(): texts.append(t)
    return " ".join(texts)

def extract_text(filename, data: bytes) -> str:
    ext = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
    if ext == "pdf":
        return extract_pdf_text(data)
    if ext in ("txt", "md", "markdown", "text"):
        return data.decode("utf-8", "ignore")
    raise ValueError("Only PDF, .txt and .md files are supported")

# ----------------------------- RAG answer -----------------------------
def extractive_answer(question, hits):
    qterms = set(tokenize(question))
    sentences = []
    for score, row in hits:
        for sent in re.split(r"(?<=[.!?])\s+", row["text"]):
            overlap = len(qterms & set(tokenize(sent)))
            if overlap: sentences.append((overlap, score, sent.strip()))
    sentences.sort(key=lambda x: (-x[0], -x[1]))
    picked, seen = [], set()
    for _, _, s in sentences:
        if s.lower() not in seen and len(s) > 15:
            picked.append(s); seen.add(s.lower())
        if len(picked) >= 4: break
    if not picked:
        picked = [hits[0][1]["text"][:400].strip()]
    return "Based on the uploaded documents:\n\n" + "\n".join("• " + s for s in picked)

def llm_answer(question, hits, project_name):
    context = "\n\n".join(f"[{i+1}] ({row['filename']}) {row['text']}" for i, (_, row) in enumerate(hits))
    payload = {
        "model": LLM_MODEL,
        "messages": [
            {"role": "system", "content": f"You are the assistant for '{project_name}'. Answer ONLY using the provided document excerpts. Cite sources like [1], [2]. If the answer is not in the excerpts, say you don't have that information."},
            {"role": "user", "content": f"Document excerpts:\n{context}\n\nQuestion: {question}"},
        ],
        "temperature": 0.2,
    }
    req = urllib.request.Request(
        LLM_BASE_URL + "/chat/completions",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {LLM_API_KEY}"},
        method="POST")
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = json.loads(resp.read().decode())
    return data["choices"][0]["message"]["content"].strip()

def answer_question(project, question, session_id, source):
    """Returns (answer, citations, conversation_id). Enforces daily limit."""
    conn = db()
    day_ago = time.time() - 86400
    used = conn.execute(
        "SELECT COUNT(*) c FROM messages m JOIN conversations cv ON cv.id=m.conversation_id "
        "WHERE cv.project_id=? AND m.role='user' AND m.created>?", (project["id"], day_ago)).fetchone()["c"]
    if used >= MAX_MSGS_DAY:
        conn.close()
        raise PermissionError(f"Daily message limit reached for this chatbot ({MAX_MSGS_DAY}/day)")
    conn.execute(
        "INSERT INTO conversations(project_id,session_id,source,created,updated) VALUES(?,?,?,?,?) "
        "ON CONFLICT(project_id,session_id) DO UPDATE SET updated=excluded.updated",
        (project["id"], session_id, source, time.time(), time.time()))
    conv = conn.execute("SELECT id FROM conversations WHERE project_id=? AND session_id=?",
                        (project["id"], session_id)).fetchone()
    conv_id = conv["id"]
    conn.execute("INSERT INTO messages(conversation_id,role,content,created) VALUES(?,?,?,?)",
                 (conv_id, "user", question, time.time()))
    conn.commit(); conn.close()

    hits = search_chunks(project["id"], question)
    if not hits:
        answer = "I don't have information about that in the uploaded documents yet. Please upload relevant documents or try a different question."
        citations = []
    else:
        citations = [{"n": i + 1, "document": row["filename"], "chunk": row["idx"],
                      "score": round(score, 3), "snippet": row["text"][:240]} for i, (score, row) in enumerate(hits)]
        if LLM_API_KEY:
            try:
                answer = llm_answer(question, hits, project["name"])
            except Exception as e:
                answer = extractive_answer(question, hits) + f"\n\n(Note: LLM provider '{LLM_PROVIDER}' call failed: {e}; showing extractive answer.)"
        else:
            answer = extractive_answer(question, hits)

    conn = db()
    conn.execute("INSERT INTO messages(conversation_id,role,content,citations,created) VALUES(?,?,?,?,?)",
                 (conv_id, "assistant", answer, json.dumps(citations), time.time()))
    conn.execute("UPDATE conversations SET updated=? WHERE id=?", (time.time(), conv_id))
    conn.commit(); conn.close()
    return answer, citations, conv_id

def project_dict(conn, p):
    docs = conn.execute("SELECT COUNT(*) c FROM documents WHERE project_id=?", (p["id"],)).fetchone()["c"]
    chunks = conn.execute("SELECT COUNT(*) c FROM chunks WHERE project_id=?", (p["id"],)).fetchone()["c"]
    msgs = conn.execute("SELECT COUNT(*) c FROM messages m JOIN conversations cv ON cv.id=m.conversation_id WHERE cv.project_id=?",
                        (p["id"],)).fetchone()["c"]
    return {"id": p["id"], "name": p["name"], "description": p["description"],
            "widget_key": p["widget_key"], "created": p["created"],
            "documents": docs, "chunks": chunks, "messages": msgs}

# ----------------------------- HTTP handler -----------------------------
class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def send_json(self, obj, status=200, cors=False):
        body = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        if cors:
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
        if cors: self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def body_json(self):
        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length) if length else b"{}"
        return json.loads(raw.decode() or "{}")

    def auth_user(self):
        token = self.headers.get("Authorization", "").replace("Bearer ", "").strip()
        return user_from_token(token)

    def do_OPTIONS(self):
        self.send_json({}, cors=True)

    def do_GET(self):
        path = urlparse(self.path).path
        try:
            if path in ("/", "/index.html"):
                return self.send_text(INDEX_HTML)
            if path == "/health":
                return self.send_json({"status": "ok", "llm_provider": LLM_PROVIDER if LLM_API_KEY else "extractive (no API key)"})
            if path == "/widget.js":
                return self.send_text(WIDGET_JS, "application/javascript", cors=True)
            m = re.match(r"^/api/widget/([\w\-]+)/info$", path)
            if m:
                conn = db(); p = conn.execute("SELECT * FROM projects WHERE widget_key=?", (m.group(1),)).fetchone(); conn.close()
                if not p: return self.send_json({"error": "Invalid widget key"}, 404, cors=True)
                return self.send_json({"name": p["name"], "description": p["description"]}, cors=True)
            if path == "/api/me":
                u = self.auth_user()
                if not u: return self.send_json({"error": "Not logged in"}, 401)
                return self.send_json({"email": u["email"], "is_admin": bool(u["is_admin"]),
                                       "limits": {"projects": MAX_PROJECTS, "docs_per_project": MAX_DOCS,
                                                  "messages_per_project_day": MAX_MSGS_DAY}})
            if path == "/api/projects":
                u = self.auth_user()
                if not u: return self.send_json({"error": "Not logged in"}, 401)
                conn = db()
                rows = conn.execute("SELECT * FROM projects WHERE user_id=? ORDER BY created DESC", (u["id"],)).fetchall()
                out = [project_dict(conn, r) for r in rows]; conn.close()
                return self.send_json({"projects": out})
            m = re.match(r"^/api/projects/(\d+)/documents$", path)
            if m:
                p = self.owned_project(int(m.group(1)))
                if not p: return
                conn = db()
                rows = conn.execute("SELECT id,filename,size,chunks,created FROM documents WHERE project_id=? ORDER BY created DESC", (p["id"],)).fetchall()
                conn.close()
                return self.send_json({"documents": [dict(r) for r in rows]})
            m = re.match(r"^/api/projects/(\d+)/conversations$", path)
            if m:
                p = self.owned_project(int(m.group(1)))
                if not p: return
                conn = db()
                rows = conn.execute(
                    "SELECT cv.id, cv.session_id, cv.source, cv.updated, COUNT(m.id) AS messages, "
                    "(SELECT content FROM messages WHERE conversation_id=cv.id ORDER BY id DESC LIMIT 1) AS last_message "
                    "FROM conversations cv LEFT JOIN messages m ON m.conversation_id=cv.id "
                    "WHERE cv.project_id=? GROUP BY cv.id ORDER BY cv.updated DESC LIMIT 100", (p["id"],)).fetchall()
                conn.close()
                return self.send_json({"conversations": [dict(r) for r in rows]})
            m = re.match(r"^/api/projects/(\d+)/conversations/(\d+)$", path)
            if m:
                p = self.owned_project(int(m.group(1)))
                if not p: return
                conn = db()
                rows = conn.execute("SELECT role,content,citations,created FROM messages WHERE conversation_id=? ORDER BY id",
                                    (int(m.group(2)),)).fetchall()
                conn.close()
                return self.send_json({"messages": [{**dict(r), "citations": json.loads(r["citations"])} for r in rows]})
            if path == "/api/admin/stats":
                u = self.auth_user()
                if not u or not u["is_admin"]: return self.send_json({"error": "Admin only"}, 403)
                conn = db()
                stats = {
                    "users": conn.execute("SELECT COUNT(*) c FROM users").fetchone()["c"],
                    "projects": conn.execute("SELECT COUNT(*) c FROM projects").fetchone()["c"],
                    "documents": conn.execute("SELECT COUNT(*) c FROM documents").fetchone()["c"],
                    "chunks": conn.execute("SELECT COUNT(*) c FROM chunks").fetchone()["c"],
                    "conversations": conn.execute("SELECT COUNT(*) c FROM conversations").fetchone()["c"],
                    "messages": conn.execute("SELECT COUNT(*) c FROM messages").fetchone()["c"],
                    "llm": {"provider": LLM_PROVIDER, "model": LLM_MODEL, "base_url": LLM_BASE_URL,
                            "configured": bool(LLM_API_KEY)},
                    "user_list": [dict(r) for r in conn.execute(
                        "SELECT u.email, u.is_admin, u.created, COUNT(p.id) AS projects FROM users u "
                        "LEFT JOIN projects p ON p.user_id=u.id GROUP BY u.id ORDER BY u.created").fetchall()],
                }
                conn.close()
                return self.send_json(stats)
            return self.send_json({"error": "Not found"}, 404)
        except Exception as e:
            return self.send_json({"error": str(e)}, 500)

    def owned_project(self, pid):
        u = self.auth_user()
        if not u:
            self.send_json({"error": "Not logged in"}, 401); return None
        conn = db()
        p = conn.execute("SELECT * FROM projects WHERE id=? AND user_id=?", (pid, u["id"])).fetchone()
        conn.close()
        if not p:
            self.send_json({"error": "Project not found"}, 404); return None
        return dict(p)

    def do_POST(self):
        path = urlparse(self.path).path
        try:
            data = self.body_json()
            if path == "/api/register":
                email = str(data.get("email", "")).strip().lower()
                password = str(data.get("password", ""))
                if "@" not in email or len(password) < 6:
                    return self.send_json({"error": "Enter a valid email and a password of at least 6 characters"}, 400)
                conn = db()
                if conn.execute("SELECT id FROM users WHERE email=?", (email,)).fetchone():
                    conn.close(); return self.send_json({"error": "Account already exists. Please log in."}, 400)
                first = conn.execute("SELECT COUNT(*) c FROM users").fetchone()["c"] == 0
                is_admin = 1 if (first or (ADMIN_EMAIL and email == ADMIN_EMAIL)) else 0
                salt = secrets.token_hex(16)
                cur = conn.execute("INSERT INTO users(email,salt,passhash,is_admin,created) VALUES(?,?,?,?,?)",
                                   (email, salt, hash_pw(password, salt), is_admin, time.time()))
                token = secrets.token_urlsafe(32)
                conn.execute("INSERT INTO sessions(token,user_id,created) VALUES(?,?,?)", (token, cur.lastrowid, time.time()))
                conn.commit(); conn.close()
                return self.send_json({"token": token, "email": email, "is_admin": bool(is_admin)})
            if path == "/api/login":
                email = str(data.get("email", "")).strip().lower()
                conn = db()
                u = conn.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
                if not u or not hmac.compare_digest(hash_pw(str(data.get("password", "")), u["salt"]), u["passhash"]):
                    conn.close(); return self.send_json({"error": "Invalid email or password"}, 401)
                token = secrets.token_urlsafe(32)
                conn.execute("INSERT INTO sessions(token,user_id,created) VALUES(?,?,?)", (token, u["id"], time.time()))
                conn.commit(); conn.close()
                return self.send_json({"token": token, "email": email, "is_admin": bool(u["is_admin"])})
            if path == "/api/projects":
                u = self.auth_user()
                if not u: return self.send_json({"error": "Not logged in"}, 401)
                name = str(data.get("name", "")).strip()
                if not name: return self.send_json({"error": "Project name is required"}, 400)
                conn = db()
                count = conn.execute("SELECT COUNT(*) c FROM projects WHERE user_id=?", (u["id"],)).fetchone()["c"]
                if count >= MAX_PROJECTS:
                    conn.close(); return self.send_json({"error": f"Project limit reached ({MAX_PROJECTS} per user)"}, 403)
                key = "kb_" + secrets.token_urlsafe(18)
                cur = conn.execute("INSERT INTO projects(user_id,name,description,widget_key,created) VALUES(?,?,?,?,?)",
                                   (u["id"], name, str(data.get("description", ""))[:300], key, time.time()))
                p = conn.execute("SELECT * FROM projects WHERE id=?", (cur.lastrowid,)).fetchone()
                out = project_dict(conn, p); conn.commit(); conn.close()
                return self.send_json({"project": out})
            m = re.match(r"^/api/projects/(\d+)/documents$", path)
            if m:
                p = self.owned_project(int(m.group(1)))
                if not p: return
                filename = str(data.get("filename", "document.txt"))
                try:
                    raw = base64.b64decode(data.get("content_base64", ""))
                except Exception:
                    return self.send_json({"error": "Invalid file data"}, 400)
                if len(raw) > MAX_FILE_BYTES:
                    return self.send_json({"error": f"File too large (max {MAX_FILE_BYTES // (1024*1024)} MB)"}, 413)
                conn = db()
                count = conn.execute("SELECT COUNT(*) c FROM documents WHERE project_id=?", (p["id"],)).fetchone()["c"]
                if count >= MAX_DOCS:
                    conn.close(); return self.send_json({"error": f"Document limit reached ({MAX_DOCS} per project)"}, 403)
                try:
                    text = extract_text(filename, raw)
                except ValueError as e:
                    conn.close(); return self.send_json({"error": str(e)}, 400)
                chunks = chunk_text(text)
                if not chunks:
                    conn.close(); return self.send_json({"error": "No readable text found in this file (scanned PDFs need OCR — not in MVP)"}, 400)
                cur = conn.execute("INSERT INTO documents(project_id,filename,size,chunks,created) VALUES(?,?,?,?,?)",
                                   (p["id"], filename, len(raw), len(chunks), time.time()))
                doc_id = cur.lastrowid
                for i, ch in enumerate(chunks):
                    conn.execute("INSERT INTO chunks(project_id,document_id,idx,text,vector) VALUES(?,?,?,?,?)",
                                 (p["id"], doc_id, i, ch, json.dumps(term_vector(ch))))
                conn.commit(); conn.close()
                return self.send_json({"document": {"id": doc_id, "filename": filename, "chunks": len(chunks),
                                                    "characters": len(text)}})
            m = re.match(r"^/api/projects/(\d+)/chat$", path)
            if m:
                p = self.owned_project(int(m.group(1)))
                if not p: return
                q = str(data.get("question", "")).strip()
                if not q: return self.send_json({"error": "Question is required"}, 400)
                try:
                    answer, citations, conv_id = answer_question(p, q, str(data.get("session_id") or "dashboard-test"), "dashboard")
                except PermissionError as e:
                    return self.send_json({"error": str(e)}, 429)
                return self.send_json({"answer": answer, "citations": citations, "conversation_id": conv_id})
            m = re.match(r"^/api/widget/([\w\-]+)/chat$", path)
            if m:
                conn = db()
                p = conn.execute("SELECT * FROM projects WHERE widget_key=?", (m.group(1),)).fetchone()
                conn.close()
                if not p: return self.send_json({"error": "Invalid widget key"}, 404, cors=True)
                q = str(data.get("question", "")).strip()
                if not q: return self.send_json({"error": "Question is required"}, 400, cors=True)
                session = str(data.get("session_id") or secrets.token_urlsafe(8))[:80]
                try:
                    answer, citations, conv_id = answer_question(dict(p), q, session, "widget")
                except PermissionError as e:
                    return self.send_json({"error": str(e)}, 429, cors=True)
                return self.send_json({"answer": answer, "citations": citations, "session_id": session}, cors=True)
            return self.send_json({"error": "Not found"}, 404)
        except Exception as e:
            return self.send_json({"error": str(e)}, 500)

    def do_DELETE(self):
        path = urlparse(self.path).path
        m = re.match(r"^/api/projects/(\d+)$", path)
        if m:
            p = self.owned_project(int(m.group(1)))
            if not p: return
            conn = db()
            conn.execute("DELETE FROM messages WHERE conversation_id IN (SELECT id FROM conversations WHERE project_id=?)", (p["id"],))
            conn.execute("DELETE FROM conversations WHERE project_id=?", (p["id"],))
            conn.execute("DELETE FROM chunks WHERE project_id=?", (p["id"],))
            conn.execute("DELETE FROM documents WHERE project_id=?", (p["id"],))
            conn.execute("DELETE FROM projects WHERE id=?", (p["id"],))
            conn.commit(); conn.close()
            return self.send_json({"deleted": True})
        return self.send_json({"error": "Not found"}, 404)

# ----------------------------- embeddable widget -----------------------------
WIDGET_JS = r"""
(function(){
  var script = document.currentScript;
  var key = script.getAttribute('data-key');
  var base = new URL(script.src).origin;
  var session = localStorage.getItem('kb_session_'+key);
  if(!session){ session = 'web-' + Math.random().toString(36).slice(2,12); localStorage.setItem('kb_session_'+key, session); }
  var css = document.createElement('style');
  css.textContent = '#kb-btn{position:fixed;right:20px;bottom:20px;width:56px;height:56px;border-radius:50%;background:#4f46e5;color:#fff;border:none;font-size:24px;cursor:pointer;box-shadow:0 4px 16px rgba(0,0,0,.3);z-index:99999}'
    + '#kb-box{position:fixed;right:20px;bottom:88px;width:340px;max-width:92vw;height:460px;max-height:75vh;background:#fff;border-radius:14px;box-shadow:0 8px 32px rgba(0,0,0,.3);display:none;flex-direction:column;overflow:hidden;z-index:99999;font-family:system-ui,sans-serif}'
    + '#kb-head{background:#4f46e5;color:#fff;padding:14px 16px;font-weight:600}'
    + '#kb-msgs{flex:1;overflow-y:auto;padding:12px;background:#f8fafc}'
    + '.kb-m{margin:6px 0;padding:9px 12px;border-radius:12px;max-width:85%;white-space:pre-wrap;font-size:14px;line-height:1.45}'
    + '.kb-u{background:#4f46e5;color:#fff;margin-left:auto}.kb-a{background:#e2e8f0;color:#0f172a}'
    + '.kb-src{font-size:11px;color:#64748b;margin-top:4px}'
    + '#kb-row{display:flex;border-top:1px solid #e2e8f0}#kb-in{flex:1;border:none;padding:12px;font-size:14px;outline:none}'
    + '#kb-send{background:#4f46e5;color:#fff;border:none;padding:0 18px;cursor:pointer}';
  document.head.appendChild(css);
  var btn = document.createElement('button'); btn.id='kb-btn'; btn.textContent='💬';
  var box = document.createElement('div'); box.id='kb-box';
  box.innerHTML = '<div id="kb-head">Chat with us</div><div id="kb-msgs"></div>'
    + '<div id="kb-row"><input id="kb-in" placeholder="Ask a question..."><button id="kb-send">Send</button></div>';
  document.body.appendChild(btn); document.body.appendChild(box);
  fetch(base + '/api/widget/' + key + '/info').then(r=>r.json()).then(d=>{
    if(d.name) document.getElementById('kb-head').textContent = d.name;
  }).catch(()=>{});
  btn.onclick = function(){ box.style.display = box.style.display==='flex' ? 'none' : 'flex'; };
  var msgs = document.getElementById('kb-msgs'), input = document.getElementById('kb-in');
  function add(text, cls, cites){
    var d = document.createElement('div'); d.className='kb-m '+cls; d.textContent=text;
    if(cites && cites.length){
      var s=document.createElement('div'); s.className='kb-src';
      s.textContent='Sources: ' + cites.map(c=>'['+c.n+'] '+c.document).join(', ');
      d.appendChild(s);
    }
    msgs.appendChild(d); msgs.scrollTop = msgs.scrollHeight; return d;
  }
  add('Hello! Ask me anything about our documents.', 'kb-a');
  function send(){
    var q = input.value.trim(); if(!q) return;
    input.value=''; add(q,'kb-u');
    var wait = add('Thinking...','kb-a');
    fetch(base + '/api/widget/' + key + '/chat', {method:'POST', headers:{'Content-Type':'application/json'},
      body: JSON.stringify({question:q, session_id:session})})
      .then(r=>r.json()).then(d=>{ wait.remove(); add(d.answer || d.error || 'Something went wrong.', 'kb-a', d.citations); })
      .catch(()=>{ wait.remove(); add('Connection error. Please try again.','kb-a'); });
  }
  document.getElementById('kb-send').onclick = send;
  input.addEventListener('keydown', e=>{ if(e.key==='Enter') send(); });
})();
"""

# ----------------------------- dashboard (single-page frontend) -----------------------------
INDEX_HTML = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>KnowledgeBot AI</title>
<style>
*{box-sizing:border-box}body{margin:0;font-family:system-ui,sans-serif;background:#0f172a;color:#e2e8f0}
header{background:#1e293b;padding:14px 24px;display:flex;justify-content:space-between;align-items:center}
h1{font-size:20px;margin:0}main{max-width:1000px;margin:0 auto;padding:24px}
.card{background:#1e293b;border:1px solid #334155;border-radius:14px;padding:20px;margin-bottom:16px}
input,textarea{width:100%;padding:11px;margin:6px 0 12px;border-radius:9px;border:1px solid #475569;background:#0f172a;color:#e2e8f0}
button{background:#4f46e5;color:#fff;border:none;padding:10px 18px;border-radius:9px;cursor:pointer;font-weight:600}
button.ghost{background:#334155}button.danger{background:#b91c1c}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(280px,1fr));gap:16px}
.proj{cursor:pointer}.proj:hover{border-color:#4f46e5}
.muted{color:#94a3b8;font-size:13px}.err{color:#f87171}.ok{color:#4ade80}
code,pre{background:#0f172a;padding:12px;border-radius:9px;display:block;overflow-x:auto;white-space:pre-wrap;word-break:break-all}
.tabs button{margin-right:8px;margin-bottom:12px}.tabs button.active{background:#7c3aed}
.msg{margin:8px 0;padding:10px 14px;border-radius:12px;max-width:85%;white-space:pre-wrap}
.msg.user{background:#4f46e5;margin-left:auto}.msg.assistant{background:#334155}
.src{font-size:12px;color:#94a3b8;margin-top:6px}
table{width:100%;border-collapse:collapse}td,th{padding:8px;border-bottom:1px solid #334155;text-align:left;font-size:14px}
.conv{cursor:pointer}.conv:hover{background:#334155}
</style></head><body>
<header><h1>🤖 KnowledgeBot AI</h1><div id="who"></div></header>
<main>
  <div id="auth" class="card" style="max-width:420px;margin:40px auto">
    <h2 id="authTitle">Log in</h2>
    <label>Email</label><input id="email" type="email" placeholder="you@company.com">
    <label>Password</label><input id="password" type="password" placeholder="At least 6 characters">
    <button id="authBtn" onclick="doAuth()">Log in</button>
    <p class="muted"><a href="#" onclick="toggleAuth(event)" id="authSwitch" style="color:#a5b4fc">New here? Create an account</a></p>
    <p id="authErr" class="err"></p>
    <p class="muted">Demo: register with any email — the first account becomes admin.</p>
  </div>

  <div id="dash" style="display:none">
    <div class="card">
      <h2>Create a chatbot project</h2>
      <input id="pname" placeholder="Project name, e.g. Support Bot">
      <input id="pdesc" placeholder="Description (optional)">
      <button onclick="createProject()">Create project</button>
      <span id="limits" class="muted"></span><p id="projErr" class="err"></p>
    </div>
    <h2>Your chatbots</h2>
    <div id="projects" class="grid"></div>
    <div id="admin" class="card" style="display:none"><h2>🛡️ Admin monitoring</h2><div id="adminBody"></div></div>
  </div>

  <div id="detail" style="display:none">
    <button class="ghost" onclick="back()">← All projects</button>
    <h2 id="dName"></h2><p id="dDesc" class="muted"></p>
    <div class="tabs">
      <button data-tab="docs" class="active" onclick="tab('docs')">📄 Documents</button>
      <button data-tab="chat" onclick="tab('chat')">💬 Test chat</button>
      <button data-tab="embed" onclick="tab('embed')">🔌 Embed widget</button>
      <button data-tab="convs" onclick="tab('convs')">👀 Live conversations</button>
    </div>
    <div id="tab-docs" class="card">
      <h3>Upload knowledge (PDF, .txt, .md)</h3>
      <input type="file" id="file" accept=".pdf,.txt,.md">
      <button onclick="upload()">Upload &amp; index</button> <span id="upMsg"></span>
      <div id="docList"></div>
    </div>
    <div id="tab-chat" class="card" style="display:none">
      <div id="chatMsgs"></div>
      <input id="q" placeholder="Ask a question about the documents..." onkeydown="if(event.key==='Enter')ask()">
      <button onclick="ask()">Ask</button>
    </div>
    <div id="tab-embed" class="card" style="display:none">
      <h3>Widget key</h3><code id="wkey"></code>
      <h3>Embed code — paste before &lt;/body&gt; on any website</h3>
      <pre id="embedCode"></pre>
      <button onclick="copyEmbed()">Copy embed code</button> <span id="copyMsg" class="ok"></span>
      <p class="muted">The chat bubble appears on that website and answers only from this project's documents.</p>
    </div>
    <div id="tab-convs" class="card" style="display:none">
      <h3>Conversations <span class="muted">(auto-refreshes every 5 seconds)</span></h3>
      <div id="convList"></div><div id="convView"></div>
    </div>
    <button class="danger" onclick="deleteProject()">Delete this project</button>
  </div>
</main>
<script>
let token = localStorage.getItem('kb_token') || '', me = null, projects = [], current = null, mode = 'login', pollTimer = null;
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
async function api(path, opts = {}) {
  const r = await fetch(path, {headers: {'Content-Type':'application/json','Authorization':'Bearer '+token}, ...opts});
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(d.error || ('HTTP ' + r.status));
  return d;
}
function toggleAuth(e){ e.preventDefault(); mode = mode==='login' ? 'register' : 'login';
  document.getElementById('authTitle').textContent = mode==='login' ? 'Log in' : 'Create account';
  document.getElementById('authBtn').textContent = mode==='login' ? 'Log in' : 'Register';
  document.getElementById('authSwitch').textContent = mode==='login' ? 'New here? Create an account' : 'Already have an account? Log in'; }
async function doAuth(){
  try {
    const d = await api('/api/' + mode, {method:'POST', body: JSON.stringify({
      email: document.getElementById('email').value, password: document.getElementById('password').value})});
    token = d.token; localStorage.setItem('kb_token', token); loadDash();
  } catch(e){ document.getElementById('authErr').textContent = e.message; }
}
function logout(){ token=''; localStorage.removeItem('kb_token'); location.reload(); }
async function loadDash(){
  me = await api('/api/me');
  document.getElementById('auth').style.display='none';
  document.getElementById('detail').style.display='none';
  document.getElementById('dash').style.display='block';
  document.getElementById('who').innerHTML = esc(me.email) + (me.is_admin?' (admin)':'') +
    ' <button class="ghost" onclick="logout()">Log out</button>';
  document.getElementById('limits').textContent =
    ` Limits: ${me.limits.projects} projects, ${me.limits.docs_per_project} docs/project, ${me.limits.messages_per_project_day} messages/project/day.`;
  const d = await api('/api/projects'); projects = d.projects;
  document.getElementById('projects').innerHTML = projects.length ? projects.map(p => `
    <div class="card proj" onclick="openProject(${p.id})"><h3>${esc(p.name)}</h3>
    <p class="muted">${esc(p.description||'')}</p>
    <p class="muted">📄 ${p.documents} docs · 🧩 ${p.chunks} chunks · 💬 ${p.messages} messages</p></div>`).join('')
    : '<p class="muted">No projects yet. Create your first chatbot above.</p>';
  if (me.is_admin) {
    const s = await api('/api/admin/stats');
    document.getElementById('admin').style.display='block';
    document.getElementById('adminBody').innerHTML =
      `<p>Users: <b>${s.users}</b> · Projects: <b>${s.projects}</b> · Documents: <b>${s.documents}</b> · Chunks: <b>${s.chunks}</b> · Conversations: <b>${s.conversations}</b> · Messages: <b>${s.messages}</b></p>
       <p class="muted">LLM: ${s.llm.configured ? esc(s.llm.provider)+' / '+esc(s.llm.model) : 'not configured (extractive answers)'}</p>
       <table><tr><th>User</th><th>Admin</th><th>Projects</th></tr>
       ${s.user_list.map(u=>`<tr><td>${esc(u.email)}</td><td>${u.is_admin?'yes':'no'}</td><td>${u.projects}</td></tr>`).join('')}</table>`;
  }
}
async function createProject(){
  try {
    await api('/api/projects', {method:'POST', body: JSON.stringify({
      name: document.getElementById('pname').value, description: document.getElementById('pdesc').value})});
    document.getElementById('pname').value=''; document.getElementById('pdesc').value=''; loadDash();
  } catch(e){ document.getElementById('projErr').textContent = e.message; }
}
function openProject(id){
  current = projects.find(p => p.id === id);
  document.getElementById('dash').style.display='none';
  document.getElementById('detail').style.display='block';
  document.getElementById('dName').textContent = current.name;
  document.getElementById('dDesc').textContent = current.description || '';
  document.getElementById('wkey').textContent = current.widget_key;
  document.getElementById('embedCode').textContent =
    `<script src="${location.origin}/widget.js" data-key="${current.widget_key}"><\/script>`;
  document.getElementById('chatMsgs').innerHTML='';
  tab('docs'); loadDocs();
}
function back(){ clearInterval(pollTimer); loadDash(); }
function tab(name){
  ['docs','chat','embed','convs'].forEach(t => {
    document.getElementById('tab-'+t).style.display = t===name ? 'block' : 'none';
    document.querySelector(`[data-tab="${t}"]`).classList.toggle('active', t===name);
  });
  clearInterval(pollTimer);
  if (name==='convs'){ loadConvs(); pollTimer = setInterval(loadConvs, 5000); }
}
async function loadDocs(){
  const d = await api(`/api/projects/${current.id}/documents`);
  document.getElementById('docList').innerHTML = d.documents.length
    ? '<table><tr><th>File</th><th>Chunks</th><th>Size</th></tr>' +
      d.documents.map(x=>`<tr><td>${esc(x.filename)}</td><td>${x.chunks}</td><td>${(x.size/1024).toFixed(1)} KB</td></tr>`).join('') + '</table>'
    : '<p class="muted">No documents yet — upload one so the chatbot has knowledge.</p>';
}
function upload(){
  const f = document.getElementById('file').files[0];
  if (!f) return alert('Choose a file first');
  const reader = new FileReader();
  reader.onload = async () => {
    try {
      const b64 = reader.result.split(',')[1];
      const d = await api(`/api/projects/${current.id}/documents`, {method:'POST',
        body: JSON.stringify({filename: f.name, content_base64: b64})});
      document.getElementById('upMsg').innerHTML =
        `<span class="ok">Indexed ${esc(d.document.filename)} into ${d.document.chunks} chunks.</span>`;
      loadDocs();
    } catch(e){ document.getElementById('upMsg').innerHTML = `<span class="err">${esc(e.message)}</span>`; }
  };
  reader.readAsDataURL(f);
}
async function ask(){
  const q = document.getElementById('q').value.trim(); if(!q) return;
  document.getElementById('q').value='';
  const box = document.getElementById('chatMsgs');
  box.innerHTML += `<div class="msg user">${esc(q)}</div>`;
  try {
    const d = await api(`/api/projects/${current.id}/chat`, {method:'POST',
      body: JSON.stringify({question: q, session_id: 'dashboard-test'})});
    const src = d.citations.length ? `<div class="src">Sources: ${d.citations.map(c=>`[${c.n}] ${esc(c.document)} (chunk ${c.chunk}, score ${c.score})`).join(' · ')}</div>` : '';
    box.innerHTML += `<div class="msg assistant">${esc(d.answer)}${src}</div>`;
  } catch(e){ box.innerHTML += `<div class="msg assistant err">${esc(e.message)}</div>`; }
}
function copyEmbed(){
  navigator.clipboard.writeText(document.getElementById('embedCode').textContent);
  document.getElementById('copyMsg').textContent = 'Copied!';
}
async function loadConvs(){
  const d = await api(`/api/projects/${current.id}/conversations`);
  document.getElementById('convList').innerHTML = d.conversations.length
    ? '<table><tr><th>Session</th><th>Source</th><th>Messages</th><th>Last message</th><th>Updated</th></tr>' +
      d.conversations.map(c=>`<tr class="conv" onclick="viewConv(${c.id})"><td>${esc(c.session_id)}</td><td>${esc(c.source)}</td><td>${c.messages}</td><td>${esc((c.last_message||'').slice(0,70))}</td><td>${new Date(c.updated*1000).toLocaleTimeString()}</td></tr>`).join('') + '</table>'
    : '<p class="muted">No conversations yet. Test the chat or embed the widget on a website.</p>';
}
async function viewConv(id){
  const d = await api(`/api/projects/${current.id}/conversations/${id}`);
  document.getElementById('convView').innerHTML = '<h4>Conversation history</h4>' + d.messages.map(m =>
    `<div class="msg ${m.role}">${esc(m.content)}${m.citations.length?`<div class="src">Sources: ${m.citations.map(c=>'['+c.n+'] '+esc(c.document)).join(', ')}</div>`:''}</div>`).join('');
}
async function deleteProject(){
  if (!confirm('Delete this project, its documents and conversations?')) return;
  await api(`/api/projects/${current.id}`, {method:'DELETE'}); back();
}
if (token) loadDash().catch(() => { token=''; localStorage.removeItem('kb_token'); });
</script></body></html>
"""

def main():
    init_db()
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"KnowledgeBot AI running at http://localhost:{PORT}")
    print(f"LLM: {LLM_PROVIDER}/{LLM_MODEL} via {LLM_BASE_URL}" if LLM_API_KEY else "LLM: not configured — extractive RAG answers (set OPENAI_API_KEY to enable)")
    server.serve_forever()

if __name__ == "__main__":
    main()
