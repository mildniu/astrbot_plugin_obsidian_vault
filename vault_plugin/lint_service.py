from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from .query_service import QueryService
from .text_utils import summarize_text, today_str


@dataclass
class LintResult:
    issues: list[str] = field(default_factory=list)
    fixed: list[str] = field(default_factory=list)


class LintService:
    LINK_PATTERN = re.compile(r"\[[^\]]+\]\(([^)]+)\)")

    def __init__(self):
        self.query_service = QueryService()

    def run(self, vault_root: Path) -> LintResult:
        result = LintResult()
        wiki_root = vault_root / "wiki"
        wiki_root.mkdir(parents=True, exist_ok=True)

        wiki_files = [
            path
            for path in wiki_root.rglob("*.md")
            if path.name not in {"index.md", "log.md"}
        ]
        entries = self.query_service._read_index(vault_root=vault_root)
        indexed_paths = {entry.relative_path for entry in entries}
        actual_paths = {path.relative_to(vault_root).as_posix(): path for path in wiki_files}

        missing_index_paths = [rel for rel in actual_paths if rel not in indexed_paths]
        if missing_index_paths:
            self._append_missing_index_entries(vault_root=vault_root, paths=missing_index_paths)
            for rel in missing_index_paths:
                result.issues.append(f"索引缺失：{rel}")
                result.fixed.append(f"已补索引：{rel}")

        dead_entries = [entry for entry in entries if entry.relative_path not in actual_paths]
        if dead_entries:
            self._mark_missing_entries(vault_root=vault_root, dead_entries=dead_entries)
            for entry in dead_entries:
                result.issues.append(f"索引指向不存在文件：{entry.relative_path}")
                result.fixed.append(f"已标记 MISSING：{entry.relative_path}")

        for wiki_path in wiki_files:
            broken = self._find_broken_links(wiki_path=wiki_path)
            for rel in broken:
                result.issues.append(f"坏链：{wiki_path.relative_to(vault_root).as_posix()} -> {rel}")

        self._append_log(vault_root=vault_root, issues=len(result.issues), fixed=len(result.fixed))
        return result

    def render_report(self, result: LintResult) -> str:
        lines = [f"体检完成：发现 {len(result.issues)} 项，自动修复 {len(result.fixed)} 项。"]
        if result.issues:
            lines.append("")
            lines.append("问题：")
            lines.extend(f"- {item}" for item in result.issues)
        if result.fixed:
            lines.append("")
            lines.append("已修复：")
            lines.extend(f"- {item}" for item in result.fixed)
        return "\n".join(lines)

    def _append_missing_index_entries(self, vault_root: Path, paths: list[str]) -> None:
        index_path = vault_root / "wiki" / "index.md"
        content = index_path.read_text(encoding="utf-8") if index_path.exists() else "# Wiki Index\n\n"
        lines = content.splitlines()
        while lines and lines[-1] == "":
            lines.pop()

        for rel in sorted(paths):
            wiki_path = vault_root / rel
            title = self._extract_title(wiki_path)
            summary = summarize_text(wiki_path.read_text(encoding="utf-8"), limit=80)
            lines.extend(["", f"- [{title}]({rel}) | {summary} | Updated: {today_str()}"])

        lines.append("")
        index_path.write_text("\n".join(lines), encoding="utf-8")

    def _mark_missing_entries(self, vault_root: Path, dead_entries) -> None:
        index_path = vault_root / "wiki" / "index.md"
        lines = index_path.read_text(encoding="utf-8").splitlines()
        updated: list[str] = []
        for line in lines:
            changed = False
            for entry in dead_entries:
                if f"]({entry.relative_path})" in line and "[MISSING]" not in line:
                    updated.append(f"[MISSING] {line}")
                    changed = True
                    break
            if not changed:
                updated.append(line)
        index_path.write_text("\n".join(updated) + "\n", encoding="utf-8")

    def _find_broken_links(self, wiki_path: Path) -> list[str]:
        broken: list[str] = []
        text = wiki_path.read_text(encoding="utf-8")
        for target in self.LINK_PATTERN.findall(text):
            if target.startswith("http://") or target.startswith("https://"):
                continue
            if target.startswith("#"):
                continue
            candidate = (wiki_path.parent / target).resolve()
            if not candidate.exists():
                broken.append(target)
        return broken

    def _append_log(self, vault_root: Path, issues: int, fixed: int) -> None:
        log_path = vault_root / "wiki" / "log.md"
        with log_path.open("a", encoding="utf-8") as fh:
            fh.write(f"\n## [{today_str()}] lint | {issues} issues found, {fixed} auto-fixed\n")

    def _extract_title(self, wiki_path: Path) -> str:
        for line in wiki_path.read_text(encoding="utf-8").splitlines():
            if line.startswith("# "):
                return line[2:].strip()
        return wiki_path.stem
