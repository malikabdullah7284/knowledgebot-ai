#!/usr/bin/env python3
"""
app.py — the starting point. This file does only ONE job: start the server.

Run it like this:
    python3 app.py
Then open http://localhost:8000 in your browser.

No virtual environment and no pip installs are needed, because the whole
project uses only Python's built-in standard library.

Where is everything else? Read the files in this order:
    1. config.py     settings and limits
    2. database.py   SQLite tables
    3. auth.py       register / login
    4. projects.py   chatbot projects + widget keys
    5. search.py     indexing + semantic search (TF-IDF)
    6. documents.py  upload PDF/txt/md, chunking
    7. admin.py      usage limits + admin monitoring
    8. chatbot.py    RAG answers + optional LLM
    9. widget.py     embed code for other websites
   10. routes.py     URL routing (connects browser to the files above)
   11. static/       dashboard page, CSS and JavaScript
"""
from http.server import ThreadingHTTPServer

import config
from database import init_db
from routes import Handler


def main():
    init_db()  # create the database tables if this is the first run
    server = ThreadingHTTPServer((config.HOST, config.PORT), Handler)
    print(f"KnowledgeBot AI running at http://localhost:{config.PORT}")
    if config.LLM_API_KEY:
        print(f"LLM: {config.LLM_PROVIDER}/{config.LLM_MODEL} via {config.LLM_BASE_URL}")
    else:
        print("LLM: not configured — extractive RAG answers (set OPENAI_API_KEY to enable)")
    server.serve_forever()


if __name__ == "__main__":
    main()
