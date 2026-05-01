from __future__ import annotations

import re
from datetime import datetime


def slugify_filename(text: str, fallback: str) -> str:
    cleaned = re.sub(r"[\\/:*?\"<>|]+", "-", text).strip()
    cleaned = re.sub(r"\s+", "-", cleaned)
    cleaned = cleaned.strip("-.")
    return cleaned or fallback


def summarize_text(text: str, limit: int = 80) -> str:
    single_line = re.sub(r"\s+", " ", text).strip()
    if len(single_line) <= limit:
        return single_line
    return single_line[:limit].rstrip() + "..."


def today_str() -> str:
    return datetime.now().strftime("%Y-%m-%d")
