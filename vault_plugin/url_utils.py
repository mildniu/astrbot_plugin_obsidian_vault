from __future__ import annotations

import re


URL_PATTERN = re.compile(r"https?://[^\s]+", re.IGNORECASE)


def extract_first_url(text: str) -> str | None:
    match = URL_PATTERN.search(text)
    if not match:
        return None
    return match.group(0)
