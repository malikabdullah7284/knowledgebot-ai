#!/usr/bin/env python3
"""End-to-end smoke test: register -> login -> project -> upload -> ask -> widget.
Starts the app on a test port with a temp DB, runs checks, shuts it down."""
import base64, json, os, subprocess, sys, tempfile, time, urllib.request

PORT = 8765
BASE = f"http://127.0.0.1:{PORT}"

def call(method, path, body=None, token=None):
    req = urllib.request.Request(BASE + path, method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Content-Type": "application/json", **({"Authorization": "Bearer " + token} if token else {})})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode() or "{}")

def main():
    tmp = tempfile.mkdtemp()
    env = {**os.environ, "PORT": str(PORT), "DB_PATH": os.path.join(tmp, "test.db")}
    proc = subprocess.Popen([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "app.py")],
                            env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    checks = []
    def check(name, ok, extra=""):
        checks.append(ok); print(f"{'PASS' if ok else 'FAIL'}  {name} {extra}")
    try:
        for _ in range(50):
            try:
                s, _ = call("GET", "/health"); break
            except Exception: time.sleep(0.2)
        s, d = call("POST", "/api/register", {"email": "demo@example.com", "password": "secret123"})
        check("register (first user = admin)", s == 200 and d.get("is_admin") is True)
        s, d = call("POST", "/api/login", {"email": "demo@example.com", "password": "secret123"})
        check("login", s == 200 and bool(d.get("token"))); token = d["token"]
        s, d = call("POST", "/api/projects", {"name": "Support Bot", "description": "Demo"}, token)
        check("create project + widget key", s == 200 and d["project"]["widget_key"].startswith("kb_"))
        pid, key = d["project"]["id"], d["project"]["widget_key"]
        doc = ("Company Handbook. Our refund policy allows customers to request a full refund "
               "within 30 days of purchase. Shipping is free for orders over 50 dollars. "
               "Support hours are Monday to Friday, 9am to 5pm Pakistan time.")
        s, d = call("POST", f"/api/projects/{pid}/documents",
                    {"filename": "handbook.txt", "content_base64": base64.b64encode(doc.encode()).decode()}, token)
        check("upload + index txt", s == 200 and d["document"]["chunks"] >= 1, str(d))
        s, d = call("POST", f"/api/projects/{pid}/chat",
                    {"question": "What is the refund policy?", "session_id": "test-1"}, token)
        check("RAG answer with citation", s == 200 and "30 days" in d["answer"] and d["citations"]
              and d["citations"][0]["document"] == "handbook.txt", d.get("answer", "")[:120])
        s, d = call("GET", f"/api/projects/{pid}/conversations", token=token)
        check("chat history / monitoring", s == 200 and len(d["conversations"]) == 1)
        s, d = call("POST", f"/api/widget/{key}/chat",
                    {"question": "When is support available?", "session_id": "visitor-1"})
        check("public widget chat", s == 200 and "9am" in d["answer"], d.get("answer", "")[:120])
        with urllib.request.urlopen(BASE + "/widget.js", timeout=10) as r:
            js = r.read().decode()
        check("widget.js served", "kb-btn" in js and "data-key" in js)
        s, d = call("GET", "/api/admin/stats", token=token)
        check("admin stats", s == 200 and d["users"] == 1 and d["projects"] == 1 and d["messages"] >= 4, str(d)[:160])
        s, d = call("POST", "/api/register", {"email": "second@example.com", "password": "secret123"})
        token2 = d["token"]
        s, d = call("GET", "/api/projects", token=token2)
        check("tenant isolation (user 2 sees no projects)", s == 200 and d["projects"] == [])
        s, d = call("GET", "/api/admin/stats", token=token2)
        check("non-admin blocked from admin", s == 403)
    finally:
        proc.terminate()
    print(f"\n{sum(checks)}/{len(checks)} checks passed")
    sys.exit(0 if all(checks) else 1)

if __name__ == "__main__":
    main()
