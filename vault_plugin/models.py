from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class VaultReport:
    vault_root: Path
    created_dirs: list[str] = field(default_factory=list)
    created_files: list[str] = field(default_factory=list)
    existing_dirs: list[str] = field(default_factory=list)
    existing_files: list[str] = field(default_factory=list)


@dataclass
class VaultStatus:
    vault_root: Path
    exists: bool
    missing_dirs: list[str] = field(default_factory=list)
    missing_files: list[str] = field(default_factory=list)


@dataclass
class IngestCommandResult:
    ok: bool
    message: str
    vault_root: Path | None = None
    raw_path: Path | None = None
    wiki_path: Path | None = None
    title: str | None = None
    action: str | None = None


@dataclass
class QueryCommandResult:
    ok: bool
    message: str
    answer: str | None = None
    matched_paths: list[str] = field(default_factory=list)
    archived_path: str | None = None


@dataclass
class AIGeneratedIngest:
    title: str
    domain: str
    summary: str
    wiki_markdown: str


@dataclass
class ToolStatus:
    name: str
    available: bool
    detail: str
