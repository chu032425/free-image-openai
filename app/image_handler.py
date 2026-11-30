# image_handler.py
#
# Free text-to-image gateway over two anonymous upstreams:
#   - Pollinations (JPEG only, capped at 768x768 area)
#   - a0.dev (jpg/png/webp, aspect-ratio driven)

import base64
import io
import math
import os
import time
from urllib.parse import quote

import requests
from PIL import Image
from gevent.lock import Semaphore
from dotenv import load_dotenv

from config import DEFAULT_CONFIGS
from ratelimit import (
    TokenBucketLimiter,
    CircuitBreaker,
    RateLimitExceeded,
    UpstreamUnavailable,
)

load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"))

POLLINATIONS_BASE = "https://image.pollinations.ai/prompt/"
A0DEV_BASE = "https://api.a0.dev/assets/image"
POLLINATIONS_MAX_AREA = 768 * 768

DEFAULT_PROVIDER = os.getenv("DEFAULT_PROVIDER", DEFAULT_CONFIGS["DEFAULT_PROVIDER"])
DEFAULT_SIZE = os.getenv("DEFAULT_SIZE", DEFAULT_CONFIGS["DEFAULT_SIZE"])
DEFAULT_RESPONSE_FORMAT = os.getenv(
    "DEFAULT_RESPONSE_FORMAT", DEFAULT_CONFIGS["DEFAULT_RESPONSE_FORMAT"]
)
DEFAULT_OUTPUT_FORMAT = os.getenv(
    "DEFAULT_OUTPUT_FORMAT", DEFAULT_CONFIGS["DEFAULT_OUTPUT_FORMAT"]
)
RESIZE_TO_REQUESTED = os.getenv(
    "RESIZE_TO_REQUESTED", str(DEFAULT_CONFIGS["RESIZE_TO_REQUESTED"])
).lower() in ("yes", "y", "true", "1", "t")

RETRY_ATTEMPTS = int(os.getenv("IMAGE_RETRY_ATTEMPTS", "2"))
RETRY_BASE_DELAY = float(os.getenv("IMAGE_RETRY_BASE_DELAY", "1.0"))
REQUEST_TIMEOUT = float(os.getenv("IMAGE_UPSTREAM_TIMEOUT", "120"))
POLLINATIONS_MIN_INTERVAL = float(os.getenv("POLLINATIONS_MIN_INTERVAL", "45"))

ALLOWED_ASPECTS = ["1:1", "16:9", "9:16", "4:5", "5:4", "4:3", "3:4", "2:3", "3:2"]
A0DEV_FORMAT_MAP = {"png": "png", "jpeg": "jpg", "webp": "webp"}
PIL_FORMAT_MAP = {"png": "PNG", "jpeg": "JPEG", "webp": "WEBP"}

# Token bucket + circuit breaker (see ratelimit.py)
LIMITER = TokenBucketLimiter()
BREAKER = CircuitBreaker()

# Pollinations free tier allows one image per IP every 45 seconds. Remember the
# last time we actually hit it so `auto` can skip straight to a0.dev instead of
# waiting for a 402/429 first.
_LAST_POLLINATIONS_AT = None
_POLLINATIONS_LOCK = Semaphore(1)

# Exposed model IDs. "auto" is a failover policy; the other two are providers.
IMAGE_MODELS = os.getenv("IMAGE_MODELS", DEFAULT_CONFIGS["IMAGE_MODELS"])
model_data = [
    {"id": model_id.strip()}
    for model_id in IMAGE_MODELS.split(",")
    if model_id.strip()
]


class ImageGenerationError(RuntimeError):
    """Raised when every upstream failed or the response could not be produced."""


def parse_size(size) -> str:
    size = str(size).strip().lower()
    if size in ("", "auto"):
        return DEFAULT_SIZE
    parts = size.split("x")
    if len(parts) != 2:
        return None
    try:
        width = int(parts[0])
        height = int(parts[1])
    except ValueError:
        return None
    if width <= 0 or height <= 0:
        return None
    return f"{width}x{height}"


def aspect_value(aspect: str) -> float:
    width, height = map(int, aspect.split(":"))
    return width / height


def a0dev_aspect(size: str) -> str:
    width, height = map(int, size.split("x"))
    target = width / height
    return min(ALLOWED_ASPECTS, key=lambda aspect: abs(aspect_value(aspect) - target))


def pollinations_url(prompt: str, size: str, seed: int) -> str:
    width, height = map(int, size.split("x"))
    area = width * height
    if area > POLLINATIONS_MAX_AREA:
        scale = math.sqrt(POLLINATIONS_MAX_AREA / area)
        width = int(width * scale)
        height = int(height * scale)
        width = max(1, width - (width % 2))
        height = max(1, height - (height % 2))
    return (
        f"{POLLINATIONS_BASE}{quote(prompt, safe='')}"
        f"?width={width}&height={height}&seed={seed}&safe=false"
    )


def a0dev_url(prompt: str, size: str, seed: int, output_format: str) -> str:
    fmt = A0DEV_FORMAT_MAP.get(output_format, "webp")
    return (
        f"{A0DEV_BASE}?text={quote(prompt, safe='')}"
        f"&aspect={a0dev_aspect(size)}&seed={seed}&format={fmt}"
    )


def build_url(provider: str, prompt: str, size: str, seed: int, output_format: str) -> str:
    if provider == "pollinations":
        return pollinations_url(prompt, size, seed)
    return a0dev_url(prompt, size, seed, output_format)


def resolve_providers(model: str) -> list:
    if model == "pollinations":
        return ["pollinations"]
    if model in ("a0dev", "a0.dev"):
        return ["a0dev"]
    return ["pollinations", "a0dev"]


def _try_use_pollinations() -> bool:
    """Atomically check and reserve a Pollinations slot for `auto` mode."""
    global _LAST_POLLINATIONS_AT
    with _POLLINATIONS_LOCK:
        now = time.monotonic()
        if (
            _LAST_POLLINATIONS_AT is not None
            and now - _LAST_POLLINATIONS_AT < POLLINATIONS_MIN_INTERVAL
        ):
            return False
        _LAST_POLLINATIONS_AT = now
        return True


def _mark_pollinations_used():
    global _LAST_POLLINATIONS_AT
    with _POLLINATIONS_LOCK:
        _LAST_POLLINATIONS_AT = time.monotonic()


def fetch_bytes(url: str, allow_retry: bool) -> bytes:
    attempts = RETRY_ATTEMPTS if allow_retry else 1
    last_error = None
    for attempt in range(1, attempts + 1):
        try:
            response = requests.get(
                url,
                timeout=REQUEST_TIMEOUT,
                headers={"User-Agent": "Mozilla/5.0"},
            )
            if response.status_code == 200:
                return response.content
            if (
                allow_retry
                and response.status_code in (402, 429, 503)
                and attempt < attempts
            ):
                retry_after = response.headers.get("Retry-After")
                try:
                    delay = (
                        float(retry_after)
                        if retry_after
                        else RETRY_BASE_DELAY * (2 ** (attempt - 1))
                    )
                except (TypeError, ValueError):
                    delay = RETRY_BASE_DELAY * (2 ** (attempt - 1))
                time.sleep(max(0.0, delay))
                continue
            response.raise_for_status()
        except requests.RequestException as exc:
            last_error = exc
            if allow_retry and attempt < attempts:
                time.sleep(RETRY_BASE_DELAY * (2 ** (attempt - 1)))
                continue
            raise
    raise last_error or RuntimeError("upstream retries exhausted")


def to_base64(data: bytes, size: str, output_format: str) -> str:
    image = Image.open(io.BytesIO(data))
    current_format = (image.format or "JPEG").upper()
    target_format = PIL_FORMAT_MAP[output_format]
    changed = False

    if RESIZE_TO_REQUESTED:
        width, height = map(int, size.split("x"))
        if image.size != (width, height):
            image = image.resize((width, height), Image.LANCZOS)
            changed = True

    if target_format == "JPEG" and image.mode in ("RGBA", "LA", "P"):
        image = image.convert("RGB")
        changed = True

    if target_format != current_format:
        changed = True

    if not changed:
        return base64.b64encode(data).decode()

    buffer = io.BytesIO()
    image.save(buffer, format=target_format)
    return base64.b64encode(buffer.getvalue()).decode()


def generate_one(prompt, model, size, response_format, output_format, seed) -> dict:
    providers = resolve_providers(model)
    last_error = None

    for index, provider in enumerate(providers):
        try:
            url = build_url(provider, prompt, size, seed, output_format)
            if response_format == "url":
                return {"url": url}
            if provider == "pollinations" and len(providers) > 1:
                if not _try_use_pollinations():
                    continue
            elif provider == "pollinations":
                _mark_pollinations_used()
            data = fetch_bytes(url, allow_retry=(index == len(providers) - 1))
            return {"b64_json": to_base64(data, size, output_format)}
        except Exception as exc:  # noqa: BLE001 - try next provider, then fail
            last_error = exc
            continue

    raise ImageGenerationError(str(last_error))


def generate_image(prompt, model, size, response_format, output_format, seed) -> dict:
    """Generate one image with rate limiting + circuit breaker.

    Raises RateLimitExceeded (429) when the queue is full / too slow,
    UpstreamUnavailable (503) when the breaker is open, and
    ImageGenerationError (502) when every upstream failed.
    """
    BREAKER.check()
    LIMITER.acquire()
    try:
        result = generate_one(prompt, model, size, response_format, output_format, seed)
    except RateLimitExceeded:
        raise
    except UpstreamUnavailable:
        raise
    except Exception:
        BREAKER.record_failure()
        raise
    else:
        BREAKER.record_success()
        return result
    finally:
        LIMITER.release()


def get_models():
    return model_data


def get_models_formatted():
    return [{"id": x["id"]} for x in model_data]
