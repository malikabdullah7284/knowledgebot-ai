"""
chatbot.py — Step 8: answering questions (features 6, 9 and 10).

This is the heart of the RAG flow:
1. Save the visitor's question in the conversation history.
2. Search the project's chunks for the most relevant pieces (search.py).
3. Build the answer ONLY from those pieces, with source citations.
   - No API key: the answer is the most relevant sentences themselves
     ("extractive" answer — simple, free, always works).
   - With an API key: an LLM (OpenAI/Groq/Ollama/...) rewrites the
     answer in natural language, still grounded in the same pieces.
4. Save the answer in the history, so the owner can monitor chats
   live from the dashboard (feature 9).
"""
import json
import re
import time
import urllib.error
import urllib.request

import admin
import config
from database import db
from search import search_chunks, tokenize


def extractive_answer(question, hits):
    """Build an answer from the best matching sentences. No AI key needed."""
    qterms = set(tokenize(question))
    sentences = []
    for score, row in hits:
        for sent in re.split(r"(?<=[.!?])\s+", row["text"]):
            overlap = len(qterms & set(tokenize(sent)))
            if overlap:
                sentences.append((overlap, score, sent.strip()))
    sentences.sort(key=lambda x: (-x[0], -x[1]))

    picked, seen = [], set()
    for _, _, s in sentences:
        if s.lower() not in seen and len(s) > 15:
            picked.append(s)
            seen.add(s.lower())
        if len(picked) >= 4:
            break
    if not picked:
        picked = [hits[0][1]["text"][:400].strip()]
    return "Based on the uploaded documents:\n\n" + "\n".join("• " + s for s in picked)


def llm_answer(question, hits, project_name):
    """Ask an OpenAI-compatible LLM to answer from the retrieved chunks only.

    Works with OpenAI, Groq, Ollama and similar providers — only the
    base URL, model name and key in config.py change (feature 10).
    """
    context = "\n\n".join(
        f"[{i + 1}] ({row['filename']}) {row['text']}"
        for i, (_, row) in enumerate(hits))
    payload = {
        "model": config.LLM_MODEL,
        "messages": [
            {"role": "system", "content":
                f"You are the assistant for '{project_name}'. Answer ONLY using the "
                "provided document excerpts. Cite sources like [1], [2]. If the answer "
                "is not in the excerpts, say you don't have that information."},
            {"role": "user", "content": f"Document excerpts:\n{context}\n\nQuestion: {question}"},
        ],
        "temperature": 0.2,
    }
    req = urllib.request.Request(
        config.LLM_BASE_URL + "/chat/completions",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json",
                 "Authorization": f"Bearer {config.LLM_API_KEY}"},
        method="POST")
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = json.loads(resp.read().decode())
    return data["choices"][0]["message"]["content"].strip()


def answer_question(project, question, session_id, source):
    """Full flow for one question. Returns (answer, citations, conversation_id).

    source is "dashboard" (owner testing) or "widget" (website visitor).
    Raises PermissionError when the daily message limit is reached.
    """
    # 1) Check the daily limit before doing any work.
    if admin.daily_message_limit_reached(project["id"]):
        raise PermissionError(
            f"Daily message limit reached for this chatbot ({config.MAX_MSGS_DAY}/day)")

    # 2) Find or create the conversation, and save the question.
    conn = db()
    conn.execute(
        "INSERT INTO conversations(project_id,session_id,source,created,updated) VALUES(?,?,?,?,?) "
        "ON CONFLICT(project_id,session_id) DO UPDATE SET updated=excluded.updated",
        (project["id"], session_id, source, time.time(), time.time()))
    conv_id = conn.execute(
        "SELECT id FROM conversations WHERE project_id=? AND session_id=?",
        (project["id"], session_id)).fetchone()["id"]
    conn.execute("INSERT INTO messages(conversation_id,role,content,created) VALUES(?,?,?,?)",
                 (conv_id, "user", question, time.time()))
    conn.commit()
    conn.close()

    # 3) Search this project's knowledge, then build the answer.
    hits = search_chunks(project["id"], question)
    if not hits:
        answer = ("I don't have information about that in the uploaded documents yet. "
                  "Please upload relevant documents or try a different question.")
        citations = []
    else:
        citations = [{"n": i + 1, "document": row["filename"], "chunk": row["idx"],
                      "score": round(score, 3), "snippet": row["text"][:240]}
                     for i, (score, row) in enumerate(hits)]
        if config.LLM_API_KEY:
            try:
                answer = llm_answer(question, hits, project["name"])
            except Exception as e:
                # Never fail the visitor: fall back to the extractive answer.
                answer = (extractive_answer(question, hits)
                          + f"\n\n(Note: LLM provider '{config.LLM_PROVIDER}' call failed: {e}; "
                            "showing extractive answer.)")
        else:
            answer = extractive_answer(question, hits)

    # 4) Save the answer so the owner can monitor the conversation.
    conn = db()
    conn.execute(
        "INSERT INTO messages(conversation_id,role,content,citations,created) VALUES(?,?,?,?,?)",
        (conv_id, "assistant", answer, json.dumps(citations), time.time()))
    conn.execute("UPDATE conversations SET updated=? WHERE id=?", (time.time(), conv_id))
    conn.commit()
    conn.close()
    return answer, citations, conv_id


# ---- Chat history for the dashboard (feature 9) ----

def list_conversations(project_id):
    """All conversations of one project, most recent first."""
    conn = db()
    rows = conn.execute(
        "SELECT cv.id, cv.session_id, cv.source, cv.updated, COUNT(m.id) AS messages, "
        "(SELECT content FROM messages WHERE conversation_id=cv.id ORDER BY id DESC LIMIT 1) "
        "AS last_message "
        "FROM conversations cv LEFT JOIN messages m ON m.conversation_id=cv.id "
        "WHERE cv.project_id=? GROUP BY cv.id ORDER BY cv.updated DESC LIMIT 100",
        (project_id,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def conversation_messages(conversation_id):
    """Every message inside one conversation, in order, with citations."""
    conn = db()
    rows = conn.execute(
        "SELECT role,content,citations,created FROM messages "
        "WHERE conversation_id=? ORDER BY id", (conversation_id,)).fetchall()
    conn.close()
    return [{**dict(r), "citations": json.loads(r["citations"])} for r in rows]
