# KnowledgeBot AI — Instructor Viva Questions and Answers

## Project explanation (30 seconds)
KnowledgeBot AI is a multi-tenant SaaS platform. A business registers, creates a chatbot project, uploads its documents (PDF, text, Markdown), and the system indexes them. Visitors ask questions and the chatbot answers only from those documents using RAG, with the source shown. The chatbot is installed on any website with a copy-paste JavaScript widget.

## Likely questions and short answers

1. **What problem does your project solve?**
   Businesses answer the same customer questions repeatedly. This chatbot answers 24/7 from the business's own documents, so staff save time and customers get instant, correct answers.

2. **What is RAG?**
   Retrieval-Augmented Generation. First the system retrieves the most relevant pieces from the uploaded documents, then generates the answer using only those pieces. This stops the AI from inventing information.

3. **How is it different from ChatGPT?**
   ChatGPT answers from general knowledge. My chatbot answers only from one business's documents, with the source shown, and each business's data is separate.

4. **What does multi-tenant mean?**
   Many users/businesses use the same platform, but each one's projects and documents are isolated. One user cannot see another user's chatbots or data. I tested this.

5. **Which technologies did you use and why?**
   Python for the backend because it is best for AI work. SQLite database for the MVP because it needs no setup. HTML/CSS/JavaScript for the dashboard and widget. TF-IDF for search. Everything is Python standard library, so it runs anywhere without installation.

6. **How does document upload and indexing work?**
   The file text is extracted, cut into overlapping chunks of about 900 characters, each chunk is converted into a TF-IDF vector, and saved in the database with its project ID.

7. **What is TF-IDF?**
   A method that gives importance to words. Words appearing often in one chunk but rarely in other chunks get high weight. A question is converted the same way, and cosine similarity finds the closest chunks.

8. **What is an embedding / vector?**
   A list of numbers representing text meaning or word importance, so the computer can compare texts mathematically instead of matching exact words only.

9. **How does the widget work?**
   Each project gets a unique widget key. The owner pastes a small JavaScript snippet into their website. The script loads the chat bubble, and questions are sent to my server with that key, so the server knows which project's knowledge to search.

10. **How do you secure passwords and data?**
    Passwords are hashed with PBKDF2 and a salt, never stored in plain text. Login sessions use tokens. Every project query checks ownership, so users only access their own data.

11. **What are usage limits and admin monitoring?**
    Limits control projects, documents, file size and messages per day per user, so the system is not abused. The admin page shows total users, projects, documents and messages.

12. **What happens if the answer is not in the documents?**
    The chatbot says it does not have that information instead of inventing an answer. This is important for business trust.

13. **What are the limitations of your MVP?**
    TF-IDF is keyword-based, not neural semantic embeddings. Scanned PDFs need OCR. SQLite is for small scale. It runs locally, not yet hosted with payments.

14. **How will you scale it?**
    Upgrade to FastAPI backend, PostgreSQL database, ChromaDB vector database, real embeddings, an LLM API for natural answers, hosting with HTTPS, and payment integration.

15. **Why FastAPI in future?**
    It is a modern Python API framework: less code, automatic data validation, automatic API documentation, and it handles many simultaneous users better.

16. **What is MCP and where does it fit?**
    Model Context Protocol is a standard for AI assistants to connect to tools and data, like USB for AI. In future, KnowledgeBot can provide an MCP server so other AI assistants can query a business's knowledge directly.

17. **How did you test it?**
    An automated smoke test with 11 checks: registration, login, project creation, upload and indexing, correct answer with citation, chat history, public widget chat, admin stats, tenant isolation, and non-admin blocking. All 11 pass.

18. **Who is the customer and how will it earn?**
    Small businesses, clinics, institutes and agencies in Pakistan. Monthly subscription in rupees, priced below international tools like Intercom that charge in dollars.

19. **Explain your file structure.**
    One file per feature in sequence: config, database, auth, projects, search, documents, admin, chatbot, widget, routes, and app.py only starts the server. The dashboard is in static/.

20. **What did you learn?**
    How RAG works end to end, how SaaS multi-tenancy and isolation work, how embeddable widgets communicate with a server, and how to structure a project cleanly file by file.

## Demo order for the instructor
1. Register/login. 2. Create project. 3. Upload document. 4. Ask a question, show answer + source. 5. Show embed code. 6. Show live conversations. 7. Show admin page. 8. State limitations and future work honestly.
