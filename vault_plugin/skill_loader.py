from __future__ import annotations

from pathlib import Path


class SkillLoader:
    def __init__(self, plugin_root: Path):
        self.plugin_root = plugin_root
        self.skills_root = plugin_root / "skills"

    def load_skill_text(self, name: str) -> str:
        path = self.skills_root / name / "SKILL.md"
        if not path.exists():
            return ""
        return path.read_text(encoding="utf-8")

    def list_skills(self) -> list[str]:
        if not self.skills_root.exists():
            return []
        return sorted([item.name for item in self.skills_root.iterdir() if item.is_dir()])
