"""Tests for environment configuration, secret hygiene, and .env.example template."""

import os
import subprocess

import pytest

from backend.app import create_app
from backend.app.config import DEFAULT_DEV_SECRET, REPO_ROOT


def test_env_example_contains_required_keys():
    env_example = os.path.join(REPO_ROOT, "backend", ".env.example")
    with open(env_example, encoding="utf-8") as fh:
        contents = fh.read()

    for required_key in [
        "SECRET_KEY=",
        "MYSQL_HOST=",
        "MYSQL_DATABASE=",
        "GITHUB_WEBHOOK_SECRET=",
        "UPLOAD_FOLDER=",
        "MAIL_SERVER=",
    ]:
        assert required_key in contents


def test_production_rejects_default_secret():
    with pytest.raises(RuntimeError):
        create_app("production", {"SECRET_KEY": DEFAULT_DEV_SECRET})

    strong_app = create_app("production", {"SECRET_KEY": "a" * 32})
    assert strong_app.config["ENV_NAME"] == "production"


def test_gitignore_excludes_env_files():
    res = subprocess.run(
        ["git", "check-ignore", ".env", "backend/.env"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0
    assert ".env" in res.stdout
