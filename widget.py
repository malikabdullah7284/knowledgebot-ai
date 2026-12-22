"""
widget.py — Step 9: the embeddable website widget (feature 8).

The owner copies ONE script tag onto any website:

    <script src="http://localhost:8000/widget.js" data-key="kb_..."></script>

That loads static/widget.js, which draws the chat bubble and talks to
the public /api/widget/... endpoints in routes.py. The data-key tells
the server WHICH chatbot should answer, so each website only gets
answers from its own project's documents.
"""
import os

import config


def widget_js():
    """Read the chat-bubble JavaScript that external websites load."""
    with open(os.path.join(config.STATIC_DIR, "widget.js"), encoding="utf-8") as f:
        return f.read()


def embed_code(base_url, widget_key):
    """The copyable script tag shown on the dashboard."""
    return f'<script src="{base_url}/widget.js" data-key="{widget_key}"></script>'
