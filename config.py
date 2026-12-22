"""
config.py — Step 1: all settings in one place.

Every other file imports its settings from here, so you never have to
hunt through the code to change a limit or a port.

Settings can be changed with environment variables, for example:
    PORT=9000 python3 app.py
If you set nothing, the default values below are used.
"""
import os

# Where the server listens. Open http://localhost:8000 in your browser.
PORT = int(os.environ.get("PORT", "8000"))
HOST = os.environ.get("HOST", "0.0.0.0")

# The SQLite database file. It is created automatically on first run.
# Delete this file if you ever want to start completely fresh.
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("DB_PATH", os.path.join(BASE_DIR, "knowledgebot.db"))

# Folder with the dashboard page, CSS and JavaScript files.
STATIC_DIR = os.path.join(BASE_DIR, "static")

# Optional: this email address always gets admin rights.
# (The very first registered user becomes admin anyway.)
ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "").strip().lower()

# ---- Usage limits (feature 11) ----
MAX_PROJECTS = int(os.environ.get("MAX_PROJECTS_PER_USER", "5"))       # chatbots per user
MAX_DOCS = int(os.environ.get("MAX_DOCS_PER_PROJECT", "20"))           # documents per chatbot
MAX_FILE_BYTES = int(os.environ.get("MAX_FILE_MB", "5")) * 1024 * 1024  # upload size
MAX_MSGS_DAY = int(os.environ.get("MAX_MESSAGES_PER_PROJECT_DAY", "200"))  # questions per day

# ---- Optional AI model (feature 10) ----
# Without an API key, answers are built directly from the document text
# (see chatbot.py). With a key, any OpenAI-compatible provider can be used:
# OpenAI, Groq, Ollama, etc. Just change the base URL and model name.
LLM_API_KEY = os.environ.get("OPENAI_API_KEY", "") or os.environ.get("LLM_API_KEY", "")
LLM_BASE_URL = (os.environ.get("OPENAI_BASE_URL", "") or os.environ.get("LLM_BASE_URL", "")
                or "https://api.openai.com/v1").rstrip("/")
LLM_MODEL = os.environ.get("LLM_MODEL", "gpt-4o-mini")
LLM_PROVIDER = os.environ.get("LLM_PROVIDER", "openai-compatible")
