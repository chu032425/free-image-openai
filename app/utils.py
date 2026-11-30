# utils.py

from flask import request, jsonify
from functools import wraps
import hmac
import os
from dotenv import load_dotenv

from config import DEFAULT_CONFIGS

load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"))


def getenv_bool(name: str, default: bool = False) -> bool:
    return os.getenv(name, str(default)).lower() in ("yes", "y", "true", "1", "t")


API_KEY = os.getenv("API_KEY", DEFAULT_CONFIGS["API_KEY"])
REQUIRE_API_KEY = getenv_bool("REQUIRE_API_KEY", DEFAULT_CONFIGS["REQUIRE_API_KEY"])
DETAILED_ERROR_LOGGING = getenv_bool(
    "DETAILED_ERROR_LOGGING", DEFAULT_CONFIGS["DETAILED_ERROR_LOGGING"]
)


def openai_error(message, status=400, *, error_type="invalid_request_error", code=None, headers=None):
    """Return an OpenAI-compatible error envelope.

    {"error": {"message": ..., "type": ..., "param": null, "code": ...}}
    """
    return jsonify({
        "error": {
            "message": message,
            "type": error_type,
            "param": None,
            "code": code,
        }
    }), status, headers or {}


def require_api_key(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not REQUIRE_API_KEY:
            return f(*args, **kwargs)

        token = None
        auth_header = request.headers.get("Authorization")
        if auth_header and auth_header.startswith("Bearer "):
            token = auth_header[len("Bearer "):].strip()
        elif request.headers.get("api-key"):
            token = request.headers.get("api-key").strip()

        if not token:
            return openai_error(
                "Missing or invalid API key",
                status=401,
                error_type="authentication_error",
                code="invalid_api_key",
            )
        if not hmac.compare_digest(token, API_KEY):
            return openai_error(
                "Invalid API key",
                status=401,
                error_type="authentication_error",
                code="invalid_api_key",
            )
        return f(*args, **kwargs)

    return decorated_function


# Mapping of image output format to MIME type
IMAGE_FORMAT_MIME_TYPES = {
    "png": "image/png",
    "jpeg": "image/jpeg",
    "webp": "image/webp",
}
