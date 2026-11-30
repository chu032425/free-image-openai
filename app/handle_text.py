# handle_text.py

import re


def prepare_image_prompt(text: str) -> str:
    """Clean a raw prompt before sending it to the upstream image models.

    Strips control characters, Markdown emphasis/links/images, HTML tags and
    collapses whitespace. Keeps the actual words so a pasted Markdown block
    still produces a sensible image.
    """
    text = str(text)
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", " ", text)
    text = re.sub(r"```[\s\S]*?```", " ", text)
    text = re.sub(r"!\[([^\]]*)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"(\*\*|__|\*|_)", " ", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()
