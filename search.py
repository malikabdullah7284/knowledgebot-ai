"""
search.py — Step 5: indexing and search (features 5 and 6, first half).

The idea in simple words:
- Every document piece ("chunk") is turned into a list of its important
  words with weights. This list is called a "vector" — here it is a
  TF-IDF vector, stored in the database as JSON.
- When a question comes, we make a vector for the question too, then
  compare it with every chunk vector of that project. The closest
  chunks (highest cosine similarity) are the most relevant ones.
- chatbot.py then builds the answer from those chunks. That whole
  flow — search first, then answer — is called RAG.

Upgrade path later: replace TF-IDF with real AI embeddings
(e.g. OpenAI text-embedding-3-small) stored in ChromaDB. The rest of
the app would not need to change.
"""
import json
import math
import re
from collections import Counter

from database import db

# Common English words that carry no meaning for search. We ignore them.
STOP = set("a an the is are was were be been being to of in on for and or with as at by from "
           "this that it its i you he she we they what which who whom how when where why can "
           "could should would do does did have has had not no yes if then than so such into "
           "about over under more most other some any each".split())


def tokenize(text):
    """Split text into meaningful lowercase words."""
    return [t for t in re.findall(r"[a-z0-9][a-z0-9\-']+", text.lower())
            if t not in STOP and len(t) > 2]


def term_vector(text):
    """Make the stored vector for one chunk: each word -> its share of the text."""
    counts = Counter(tokenize(text))
    total = sum(counts.values()) or 1
    return {t: c / total for t, c in counts.items()}


def search_chunks(project_id, query, top_k=4):
    """Find the top_k most relevant chunks of one project for a question.

    Returns a list of (score, chunk_row), best first.
    Only this project's chunks are searched — knowledge stays separate.
    """
    conn = db()
    rows = conn.execute(
        "SELECT c.*, d.filename FROM chunks c JOIN documents d ON d.id=c.document_id "
        "WHERE c.project_id=?", (project_id,)).fetchall()
    conn.close()
    if not rows:
        return []

    vectors = [json.loads(r["vector"]) for r in rows]
    n = len(rows)

    # IDF: rare words are more informative than common words, so they
    # get a bigger weight. df = in how many chunks does the word appear?
    df = Counter()
    for v in vectors:
        for t in v:
            df[t] += 1
    idf = {t: math.log((n + 1) / (c + 1)) + 1.0 for t, c in df.items()}

    # Vector for the question, weighted the same way.
    qv = {t: tf * idf.get(t, math.log(n + 1) + 1.0) for t, tf in term_vector(query).items()}
    qnorm = math.sqrt(sum(v * v for v in qv.values())) or 1.0

    # Cosine similarity between the question and every chunk.
    scored = []
    for row, vec in zip(rows, vectors):
        dot = sum(qv[t] * vec.get(t, 0) * idf.get(t, 1.0) for t in qv)
        dnorm = math.sqrt(sum((tf * idf.get(t, 1.0)) ** 2 for t, tf in vec.items())) or 1.0
        score = dot / (qnorm * dnorm)
        if score > 0.01:
            scored.append((score, row))
    scored.sort(key=lambda x: -x[0])
    return scored[:top_k]
