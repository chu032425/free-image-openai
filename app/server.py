# server.py
#
# OpenAI-compatible image generation service backed by two free upstreams.

from gevent import monkey

monkey.patch_all()

import os
import random
import time
import traceback
import uuid

from dotenv import load_dotenv
from flask import Flask, jsonify, request
from gevent.pywsgi import WSGIServer

from config import DEFAULT_CONFIGS
from handle_text import prepare_image_prompt
from image_handler import (
    generate_image,
    get_models_formatted,
    parse_size,
    ImageGenerationError,
    LIMITER,
    BREAKER,
)
from ratelimit import RateLimitExceeded, UpstreamUnavailable
from utils import getenv_bool, require_api_key, openai_error, DETAILED_ERROR_LOGGING

APP_VERSION = "0.0.1"

app = Flask(__name__)
load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"))

API_KEY = os.getenv("API_KEY", DEFAULT_CONFIGS["API_KEY"])
PORT = int(os.getenv("PORT", str(DEFAULT_CONFIGS["PORT"])))

DEFAULT_PROVIDER = os.getenv("DEFAULT_PROVIDER", DEFAULT_CONFIGS["DEFAULT_PROVIDER"])
DEFAULT_SIZE = os.getenv("DEFAULT_SIZE", DEFAULT_CONFIGS["DEFAULT_SIZE"])
DEFAULT_RESPONSE_FORMAT = os.getenv(
    "DEFAULT_RESPONSE_FORMAT", DEFAULT_CONFIGS["DEFAULT_RESPONSE_FORMAT"]
)
DEFAULT_OUTPUT_FORMAT = os.getenv(
    "DEFAULT_OUTPUT_FORMAT", DEFAULT_CONFIGS["DEFAULT_OUTPUT_FORMAT"]
)
PROMPT_CLEANING = getenv_bool("PROMPT_CLEANING", DEFAULT_CONFIGS["PROMPT_CLEANING"])

VALID_RESPONSE_FORMATS = {"url", "b64_json"}
VALID_OUTPUT_FORMATS = {"png", "jpeg", "webp"}
VALID_MODELS = {item["id"] for item in get_models_formatted()}
VALID_MODELS.add("a0.dev")


@app.after_request
def _add_request_id(response):
    """Expose an OpenAI-style x-request-id header on every response."""
    response.headers.setdefault("x-request-id", uuid.uuid4().hex)
    return response


def _validate_request(data):
    """Validate and normalise an OpenAI-compatible image generation request."""
    if not data or "prompt" not in data:
        raise ValueError("Missing 'prompt' in request body")

    prompt = data.get("prompt")
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("'prompt' must be a non-empty string")

    if PROMPT_CLEANING:
        prompt = prepare_image_prompt(prompt)
    if not prompt:
        raise ValueError("'prompt' is empty after cleaning")

    model = data.get("model", DEFAULT_PROVIDER)
    if model not in VALID_MODELS:
        raise ValueError("model must be one of: auto, pollinations, a0dev")

    n = int(data.get("n", 1))
    if n < 1 or n > 10:
        raise ValueError("'n' must be between 1 and 10")

    size = parse_size(data.get("size", DEFAULT_SIZE))
    if size is None:
        raise ValueError("'size' must be in the form WxH, for example 1024x1024")

    response_format = data.get("response_format", DEFAULT_RESPONSE_FORMAT)
    if response_format not in VALID_RESPONSE_FORMATS:
        raise ValueError("response_format must be one of: url, b64_json")

    output_format = data.get("output_format", DEFAULT_OUTPUT_FORMAT)
    if output_format not in VALID_OUTPUT_FORMATS:
        raise ValueError("output_format must be one of: png, jpeg, webp")

    seed = data.get("seed")
    if seed is not None:
        seed = int(seed)

    return prompt, model, n, size, response_format, output_format, seed


@app.route("/health", methods=["GET"])
@app.route("/healthz", methods=["GET"])
def health():
    """Liveness probe. No auth, no network calls."""
    return jsonify({
        "status": "ok",
        "version": APP_VERSION,
        "rate_limit": LIMITER.snapshot(),
        "breaker": BREAKER.snapshot(),
    })


@app.route("/v1/images/generations", methods=["POST"])
@app.route("/images/generations", methods=["POST"])
@require_api_key
def create_image():
    try:
        data = request.json
        prompt, model, n, size, response_format, output_format, seed = _validate_request(data)

        base_seed = seed if seed is not None else random.randrange(0, 2**31)
        items = []
        for index in range(n):
            items.append(
                generate_image(
                    prompt,
                    model,
                    size,
                    response_format,
                    output_format,
                    base_seed + index,
                )
            )
        return jsonify({"created": int(time.time()), "data": items})

    except RateLimitExceeded as e:
        return openai_error(
            str(e),
            status=429,
            error_type="rate_limit_error",
            code="rate_limit_exceeded",
            headers={"Retry-After": str(e.retry_after)},
        )
    except UpstreamUnavailable as e:
        return openai_error(
            str(e),
            status=503,
            error_type="server_error",
            code="upstream_unavailable",
            headers={"Retry-After": str(e.retry_after)},
        )
    except ValueError as e:
        return openai_error(str(e), status=400, error_type="invalid_request_error", code="invalid_request")
    except ImageGenerationError as e:
        return openai_error(str(e), status=502, error_type="upstream_error", code="image_generation_failed")
    except Exception as e:
        if DETAILED_ERROR_LOGGING:
            app.logger.error(f"Error in create_image: {str(e)}\n{traceback.format_exc()}")
        else:
            app.logger.error(f"Error in create_image: {str(e)}")
        return openai_error(
            "An internal server error occurred",
            status=500,
            error_type="server_error",
            code="internal_error",
        )


@app.route("/v1/models", methods=["GET", "POST"])
@app.route("/models", methods=["GET", "POST"])
@app.route("/v1/images/models", methods=["GET", "POST"])
@app.route("/images/models", methods=["GET", "POST"])
@require_api_key
def list_models():
    data = [
        {"id": model["id"], "object": "model", "created": 0, "owned_by": "free-image"}
        for model in get_models_formatted()
    ]
    return jsonify({"object": "list", "data": data})


@app.route("/v1/models/<model_id>", methods=["GET"])
@app.route("/models/<model_id>", methods=["GET"])
@require_api_key
def get_model_by_id(model_id):
    for model in get_models_formatted():
        if model["id"] == model_id:
            return jsonify({
                "id": model["id"],
                "object": "model",
                "created": 0,
                "owned_by": "free-image",
            })
    return openai_error(
        f"Model '{model_id}' not found",
        status=404,
        error_type="invalid_request_error",
        code="model_not_found",
    )


def _startup_banner():
    print(" Free image gateway (OpenAI-compatible /v1/images/generations)", flush=True)
    print(f" version: {APP_VERSION}", flush=True)
    print(" * Serving free-image-openai", flush=True)
    print(f" * Server running on http://localhost:{PORT}", flush=True)
    print(f" * Image endpoint: http://localhost:{PORT}/v1/images/generations", flush=True)
    if API_KEY == DEFAULT_CONFIGS["API_KEY"]:
        print(" * WARNING: API_KEY is still the default 'your_api_key_here' — set API_KEY!", flush=True)
    print(" ", flush=True)


if __name__ == "__main__":
    _startup_banner()
    http_server = WSGIServer(("0.0.0.0", PORT), app)
    http_server.serve_forever()
