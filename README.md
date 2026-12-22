# KnowledgeBot AI

**Upload your business documents once. Get a website chatbot that answers customers only from that information — with the source shown.**

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)
![Status: MVP](https://img.shields.io/badge/Status-Working%20MVP-teal)
![Dependencies: Zero](https://img.shields.io/badge/Dependencies-Zero-brightgreen)

KnowledgeBot AI is a multi-tenant RAG chatbot platform for businesses. A business
registers, creates a chatbot project, uploads its documents (price lists,
policies, FAQs, manuals), and installs the chatbot on its website with one
copy-paste JavaScript snippet. Visitors ask questions in their own words, and
the chatbot answers from that business's documents only — never from general
internet knowledge — so it does not invent prices or policies.

This MVP is **zero-dependency Python 3** (standard library only:
`http.server` + `sqlite3`). It runs anywhere with no installs, no virtual
environment, and no API keys.

<p align="center">
  <img src="docs/screenshots/dashboard.png" alt="KnowledgeBot AI dashboard" width="260">
  <img src="docs/screenshots/test-chat.png" alt="Test chat with cited answer" width="260">
  <img src="docs/screenshots/embed-widget.png" alt="Embed widget code" width="260">
</p>

## Features

1. **User login and registration** — email/password with PBKDF2-hashed passwords and token sessions.
2. **Multi-project dashboard** — one account, many chatbot projects, with document/chunk/message counts.
3. **Separate knowledge per chatbot** — multi-tenant isolation; one business's data never mixes with another's (covered by tests).
4. **Document upload** — PDF, text (`.txt`) and Markdown (`.md`) files.
5. **Document indexing** — text is extracted, cut into overlapping chunks, and stored with search vectors.
6. **Semantic search and RAG answers** — relevant chunks are retrieved first, then the answer is built from them with source citations.
7. **Widget key generation** — a unique `kb_...` key for every chatbot project.
8. **Copyable JavaScript embed code** — one script tag adds a chat bubble to any website.
9. **Chat history and live monitoring** — owners watch visitor conversations in the dashboard, auto-refreshing every 5 seconds.
10. **Optional multiple LLM providers** — any OpenAI-compatible API (OpenAI, Groq, Ollama, …) can generate smoother answers from the same retrieved chunks.
11. **Usage limits and admin monitoring** — per-user project/document/message limits and an admin panel with platform statistics.

## How it works

1. The owner creates a chatbot project in the dashboard.
2. Company documents are uploaded and indexed (chunked + vectorised).
3. A visitor on the business website asks a question in the chat bubble.
4. The server uses the widget key to find the right project, retrieves the most relevant document chunks, and builds the answer from them.
5. The answer is shown to the visitor **with its source document**, and saved to chat history for the owner to monitor.

Two people use the system: the **owner** (the business, who registers and uploads documents) and the **visitor** (the business's customer, who only asks questions — no login needed).

## Quick start

```bash
git clone https://github.com/malikabdullah7284/knowledgebot-ai.git
cd knowledgebot-ai
python3 app.py
# open http://localhost:8000
```

Register with any email and password — **the first account becomes admin**.

On Windows, if `python` is not recognised, use `py app.py`.

Or run with Docker:

```bash
docker compose up --build
# open http://localhost:8000
```

### Do I need a virtual environment?

**No — not for this project.** A virtual environment is a private folder of
installed packages for one project. You need one when a project uses packages
installed with `pip` (like FastAPI or Django). KnowledgeBot AI uses only
Python's built-in standard library, so there is nothing to install: no venv,
no `pip install`, no `requirements.txt`.

Later, when upgrading to FastAPI and ChromaDB (see Roadmap), those are pip
packages — that is the moment to create one:

```bash
python3 -m venv venv          # create it (once)
source venv/bin/activate      # activate on Linux/Mac
venv\Scripts\activate         # activate on Windows
pip install fastapi uvicorn   # install packages inside the venv
```

## Demo flow (2 minutes)

1. Register and log in.
2. Create a project, for example **Support Bot**.
3. Open it → **Documents** → upload `sample-handbook.txt` (included) or your own PDF/.txt/.md. It is chunked and indexed instantly.
4. **Test chat** → ask *"What is the refund policy?"* → answer with the cited source document.
5. **Embed widget** → copy the script tag and paste it into any HTML page before `</body>`. A chat bubble appears and answers from this project's documents only.
6. **Live conversations** → watch chats appear in near real time; click one to see the full history.
7. Create a second account to verify tenant isolation: it sees none of the first user's projects.

## Architecture

### RAG in plain English

**RAG (Retrieval-Augmented Generation)** is the core idea. Instead of an AI
answering from general memory, the system first **retrieves** the right pieces
from the business's documents, then **generates** the answer using only those
pieces. If the answer is not in the documents, the chatbot says so instead of
inventing one — that is what makes it trustworthy for business use.

In this MVP, retrieval uses **TF-IDF vectors**: words that are frequent in one
chunk but rare in others get high weight, the question is converted the same
way, and cosine similarity finds the closest chunks. Answers are extractive
(the most relevant sentences, with citations) by default, or LLM-generated
from the same chunks when an API key is configured.

### Request flow

A visitor asks in the widget (`static/widget.js`) → the request arrives in
`routes.py` → `chatbot.py` checks the usage limit (`admin.py`), searches the
project's chunks (`search.py`), builds the answer, and saves the conversation
(`database.py`) → the reply returns as JSON and the bubble shows it with sources.

### Project structure

The code is split into small files, **one feature per file**, numbered in the
order a request flows through the app. Each file starts with a simple-English
explanation, so the project can be read top to bottom like a story.

```
knowledgebot-ai/
├── app.py              START HERE. Tiny entry point: starts the server.
├── config.py           1. All settings: port, database, limits, LLM provider.
├── database.py         2. SQLite connection + tables (users, sessions,
│                          projects, documents, chunks, conversations, messages).
├── auth.py             3. Register / login. Passwords hashed, never stored raw.
├── projects.py         4. Chatbot projects + unique widget key per chatbot.
├── search.py           5. Indexing + TF-IDF semantic search.
├── documents.py        6. PDF/.txt/.md upload, text extraction, chunking.
├── admin.py            7. Usage limits + admin monitoring numbers.
├── chatbot.py          8. The RAG brain: search → answer with citations →
│                          save chat history for live monitoring.
├── widget.py           9. Embeddable widget: serves the chat-bubble JS and
│                          builds the copyable script tag.
├── routes.py          10. URL routing only. No business logic.
├── static/            11. The dashboard the user sees in the browser:
│   ├── dashboard.html     page structure (login, projects, tabs)
│   ├── style.css          design system
│   ├── dashboard.js       dashboard behaviour (calls the API)
│   └── widget.js          chat bubble for OTHER websites
├── docs/
│   ├── screenshots/       product screenshots used in this README
│   └── viva-questions.md  instructor viva questions and answers
├── sample-handbook.txt    Demo document to upload and test with.
├── smoke_test.py          Automated end-to-end test (11 checks).
├── Dockerfile             Container recipe.
├── docker-compose.yml     One-command Docker run with a data volume.
├── legacy/                Original single-file version, kept for reference.
└── knowledgebot.db        Created on first run (SQLite; delete to reset).
```

### API summary

`POST /api/register|login`, `GET /api/me`, `GET|POST /api/projects`,
`POST /api/projects/{id}/documents`, `POST /api/projects/{id}/chat`,
`GET /api/projects/{id}/conversations[/{cid}]`, `DELETE /api/projects/{id}`,
`GET /api/admin/stats`, public `GET /widget.js`, `GET /api/widget/{key}/info`,
`POST /api/widget/{key}/chat`, `GET /health`.
All routing lives in `routes.py`; each route calls one module function.

## Tech stack

**Current MVP**

| Layer | Technology |
|---|---|
| Backend | Python 3 standard library (`http.server`) |
| Database | SQLite |
| Search | TF-IDF vectors + cosine similarity |
| Frontend | HTML, CSS, vanilla JavaScript |
| Widget | Embeddable JavaScript chat bubble |
| Deployment | Docker / Docker Compose |
| AI answers | Extractive RAG, optional OpenAI-compatible LLM |

**Roadmap stack** (from the original proposal): FastAPI backend, PostgreSQL
database, ChromaDB vector database with neural embeddings, Next.js frontend,
hosted deployment with HTTPS, payments, and an MCP server (see below).

## Optional: LLM-generated answers

Without a key, answers are extractive. Set any OpenAI-compatible provider for
generated answers grounded in the same retrieved chunks:

```bash
# OpenAI
OPENAI_API_KEY=sk-... LLM_MODEL=gpt-4o-mini python3 app.py

# Groq
OPENAI_API_KEY=gsk_... OPENAI_BASE_URL=https://api.groq.com/openai/v1 LLM_MODEL=llama-3.3-70b-versatile LLM_PROVIDER=groq python3 app.py

# Local Ollama
OPENAI_API_KEY=ollama OPENAI_BASE_URL=http://localhost:11434/v1 LLM_MODEL=llama3.1 LLM_PROVIDER=ollama python3 app.py
```

If the LLM call fails, the app falls back to the extractive answer and says so.

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `PORT` / `HOST` | `8000` / `0.0.0.0` | Server bind |
| `DB_PATH` | `./knowledgebot.db` | SQLite file |
| `ADMIN_EMAIL` | — | This email is admin (first registered user is admin anyway) |
| `MAX_PROJECTS_PER_USER` | `5` | Usage limit |
| `MAX_DOCS_PER_PROJECT` | `20` | Usage limit |
| `MAX_FILE_MB` | `5` | Upload size limit |
| `MAX_MESSAGES_PER_PROJECT_DAY` | `200` | Usage limit |
| `OPENAI_API_KEY` / `LLM_API_KEY` | — | Enables LLM answers |
| `OPENAI_BASE_URL` / `LLM_BASE_URL` | `https://api.openai.com/v1` | Provider endpoint |
| `LLM_MODEL` / `LLM_PROVIDER` | `gpt-4o-mini` / `openai-compatible` | Model and label shown in admin |

## Testing

An automated end-to-end smoke test covers the full flow — registration,
login, project creation with widget key, document upload and indexing, a RAG
answer with citation, chat history and monitoring, public widget chat, admin
statistics, tenant isolation, and non-admin access blocking:

```bash
python3 smoke_test.py
# 11/11 checks passed
```

## Limitations (honest MVP status)

- **Embeddings are TF-IDF, not neural.** Keyword-based retrieval is weaker on heavily paraphrased questions. Next: real embeddings stored in ChromaDB or pgvector — only `search.py` needs to change.
- **PDF extraction is best-effort.** Text-based PDFs work, including multi-filter ReportLab PDFs; scanned PDFs need OCR, and complex layouts may lose ordering.
- **SQLite is for small scale.** PostgreSQL is the production step; the schema is already relational.
- **Auth is basic.** No email verification, password reset, or rate limiting beyond message caps yet. Serve over HTTPS before public launch.
- **No billing yet.** Usage limits are global settings, ready to become per-plan limits.
- **Runs locally.** Production needs hosting, a domain, HTTPS, backups, and a real vector database.

## Roadmap

- [ ] FastAPI backend with automatic API documentation
- [ ] PostgreSQL + ChromaDB with neural embeddings
- [ ] Next.js frontend
- [ ] Hosted deployment with HTTPS and a custom domain
- [ ] Email verification, password reset, stronger rate limiting
- [ ] Subscription plans and payment collection
- [ ] Pilot with a real business and collect feedback
- [ ] **MCP server** — Model Context Protocol is a standard that lets AI assistants connect to tools and data in one common way, like USB for AI. An MCP server would let other AI assistants query a business's KnowledgeBot knowledge directly.

## Author

**Malik Muhammad Abdullah** — Computer Science student, University of Agriculture Faisalabad, Pakistan. Building AI automation and computer-vision products for businesses.

- GitHub: [malikabdullah7284](https://github.com/malikabdullah7284)
- LinkedIn: [linkedin.com/in/malik-abdullahawan](https://linkedin.com/in/malik-abdullahawan)

## License

This project is licensed under the [MIT License](LICENSE).
