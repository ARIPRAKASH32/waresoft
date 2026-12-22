"""Root WSGI application entrypoint bridging Ari's frontend with the Datcha Flask backend."""

import os

from backend.app import create_app
from backend.app.extensions import db
from backend.app.services.seed_service import seed_environment

app = create_app(os.environ.get("FLASK_ENV", "development"))

with app.app_context():
    db.create_all()
    if not app.config.get("TESTING"):
        seed_environment()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=app.config.get("DEBUG", True))
