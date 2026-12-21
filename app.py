"""Root WSGI application entrypoint bridging Ari's frontend with the Datcha Flask backend."""

import os

from backend.app import create_app
from backend.app.extensions import db
from backend.app.services.rbac_service import seed_rbac

app = create_app(
    os.environ.get("FLASK_ENV", "development"),
    {"ALLOW_LEGACY_DEMO_LOGIN": True},
)

with app.app_context():
    db.create_all()
    seed_rbac(commit=True)

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=app.config.get("DEBUG", True))
