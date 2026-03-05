"""
Authentication helper for user-based OAuth in Databricks Apps.

Databricks Apps proxy user requests and include the user's OAuth token
in the request headers. This module extracts that token and creates
user-scoped WorkspaceClient instances.

When running locally (development), falls back to environment variables.
"""

import os
from databricks.sdk import WorkspaceClient


def get_user_headers(flask_request) -> dict:
    """
    Extract Databricks user auth headers from a Flask request.
    Returns a dict with Authorization header if present.
    """
    headers = {}
    auth = flask_request.headers.get("Authorization")
    if auth:
        headers["Authorization"] = auth
    return headers


def get_user_token(flask_request) -> str | None:
    """Extract the Bearer token from the Flask request Authorization header."""
    auth = flask_request.headers.get("Authorization", "")
    if auth.startswith("Bearer "):
        return auth[len("Bearer "):]
    return None


def get_user_workspace_client(flask_request) -> WorkspaceClient:
    """
    Create a WorkspaceClient scoped to the logged-in user.

    In Databricks Apps, the user's OAuth token is passed via headers.
    Locally, falls back to env vars (DATABRICKS_HOST + DATABRICKS_TOKEN).
    """
    token = get_user_token(flask_request)
    host = os.environ.get("DATABRICKS_HOST", "")

    if token and host:
        return WorkspaceClient(host=host, token=token)

    # Fallback: default SDK auth (env vars, profile, etc.)
    return WorkspaceClient()
