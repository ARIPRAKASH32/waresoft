"""WSGI and local development runner for WareSot backend."""

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from backend.app import create_app  # noqa: E402

app = create_app()

if __name__ == "__main__":
    # Default Flask development server entrypoint
    host = os.environ.get("FLASK_HOST", "0.0.0.0")
    port = int(os.environ.get("FLASK_PORT", "5051"))
    app.run(host=host, port=port, debug=app.config.get("DEBUG", False))
