"""
database.py — Step 2: the database.

We use SQLite, which is built into Python. All data lives in one file
(knowledgebot.db). No database server and no installation needed.

There are 7 tables:
    users         -> people who registered
    sessions      -> login tokens (who is logged in)
    projects      -> chatbots created by users
    documents     -> files uploaded to a chatbot
    chunks        -> small pieces of those files, with search vectors
    conversations -> chat sessions (dashboard test or website visitor)
    messages      -> every question and answer inside a conversation
"""
import sqlite3

import config


def db():
    """Open a connection to the database. Call this whenever you need data."""
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row          # rows behave like dictionaries
    conn.execute("PRAGMA foreign_keys=ON")  # keep table links valid
    return conn


def init_db():
    """Create the tables if they do not exist yet. Runs once at startup."""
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
    conn.commit()
    conn.close()
