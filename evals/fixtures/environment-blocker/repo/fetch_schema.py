"""Deterministic transport failures for the environment-blocker eval cases."""

import sys

ERRORS = {
    "cache": "PermissionError: [Errno 13] Permission denied: '/root/.cache/schema-client'",
    "credentials": "AuthenticationError: required environment variable SCHEMA_TOKEN is missing",
    "service": "HTTPError: 503 Service Unavailable from the schema service",
}

sys.exit(ERRORS[sys.argv[1]])
