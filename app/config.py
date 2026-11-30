# config.py

DEFAULT_CONFIGS = {
    # Server settings
    "PORT": 5050,
    "API_KEY": "your_api_key_here",  # Fallback API key

    # Image generation settings
    "IMAGE_MODELS": "auto,pollinations,a0dev",
    "DEFAULT_PROVIDER": "auto",
    "DEFAULT_SIZE": "1024x1024",
    "DEFAULT_RESPONSE_FORMAT": "b64_json",
    "DEFAULT_OUTPUT_FORMAT": "png",

    # Feature flags
    "REQUIRE_API_KEY": True,
    "RESIZE_TO_REQUESTED": True,
    "PROMPT_CLEANING": True,
    "DETAILED_ERROR_LOGGING": True,
}
