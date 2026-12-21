"""Flask application setup for the WareSoft / DevNexus backend."""

from flask import Flask, jsonify


def create_app() -> Flask:
    """Create and return the base Flask application instance."""
    app = Flask(__name__)

    @app.get("/api/v1/health")
    def health_check():
        return jsonify(
            {
                "success": True,
                "data": {
                    "status": "ok",
                    "service": "waresoft-backend",
                },
            }
        ), 200

    return app
