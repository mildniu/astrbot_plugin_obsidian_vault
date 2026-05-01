from __future__ import annotations

import json
import re
from dataclasses import dataclass
from os import path as ospath
from pathlib import Path

from .models import AIGeneratedIngest
from .text_utils import summarize_text, today_str, slugify_filename


@dataclass
class ParsedIngestInput:
    body: str
    title: str | None = None
    domain: str | None = None


@dataclass
class IngestResult:
    vault_root: Path
    raw_path: Path
    wiki_path: Path
    title: str
    action: str
    index_updated: bool
    log_updated: bool


class IngestService:
    DEFAULT_DOMAIN = "未分类"

    def parse_command_text(self, raw_input: str) -> ParsedIngestInput:
        text = raw_input.strip()
        for prefix in ("/wiki_ingest", "/vault_ingest", "/收录", "收录"):
            if text.startswith(prefix):
                text = text[len(prefix):].strip()
                break

        if not text:
            raise ValueError("请在“收录”后面提供要收录的内容。")

        first_line, has_more_lines = self._split_first_line(text)
        if not has_more_lines:
            parts = [part.strip() for part in first_line.split("|", 2)]
            if len(parts) >= 2 and parts[0] and parts[1]:
                title = parts[0]
                body = parts[1]
                domain = parts[2] if len(parts) > 2 and parts[2] else None
                return ParsedIngestInput(body=body, title=title, domain=domain)

        return ParsedIngestInput(body=text)

    def _split_first_line(self, text: str) -> tuple[str, bool]:
        lines = text.splitlines()
        if not lines:
            return text, False
        return lines[0], len(lines) > 1

    def build_llm_prompt(self, ai_config_text: str, raw_body: str, skill_context: str = "") -> tuple[str, str]:
        system_prompt = (
            "你是一个本地 Markdown 知识库整理助手。"
            "请把原始内容整理成适合长期积累的笔记。"
            "如果给了 Obsidian 技能规则，就按 Obsidian 风格输出 wiki_markdown。"
            "输出必须是 JSON，不要附带解释。"
        )
        prompt = (
            "请根据下面的知识库规则和原始内容，返回 JSON。字段必须严格包含："
            'title, domain, summary, wiki_markdown。'
            "要求："
            f"domain 尽量复用已有主题，不合适时用“{self.DEFAULT_DOMAIN}”；"
            "title 要简洁明确；"
            "summary 用 1 句话概括；"
            "wiki_markdown 直接返回整理后的 Markdown 正文，不要包含 Sources。"
            "\n\nAI_CONFIG.md 内容：\n"
            f"{ai_config_text}\n\n"
            "Skill 内容：\n"
            f"{skill_context}\n\n"
            "原始内容：\n"
            f"{raw_body}\n"
        )
        return system_prompt, prompt

    def parse_llm_output(self, text: str) -> AIGeneratedIngest:
        candidate = text.strip()
        if candidate.startswith("```"):
            candidate = re.sub(r"^```[a-zA-Z0-9_-]*\s*", "", candidate)
            candidate = re.sub(r"\s*```$", "", candidate).strip()

        data = json.loads(candidate)
        title = str(data.get("title", "")).strip()
        domain = str(data.get("domain", "")).strip() or self.DEFAULT_DOMAIN
        summary = str(data.get("summary", "")).strip()
        wiki_markdown = str(data.get("wiki_markdown", "")).strip()

        if not title:
            raise ValueError("模型没有返回有效标题")
        if not wiki_markdown:
            raise ValueError("模型没有返回有效 wiki 内容")
        if not summary:
            summary = summarize_text(wiki_markdown, limit=80)

        return AIGeneratedIngest(
            title=title,
            domain=domain,
            summary=summary,
            wiki_markdown=wiki_markdown,
        )

    def build_fallback_generation(self, parsed: ParsedIngestInput) -> AIGeneratedIngest:
        body = parsed.body.strip()
        title = parsed.title or summarize_text(body, limit=20).replace("...", "") or "未命名笔记"
        domain = parsed.domain or self.DEFAULT_DOMAIN
        summary = summarize_text(body, limit=80)
        wiki_markdown = (
            "## Summary\n\n"
            f"{summary}\n\n"
            "## Notes\n\n"
            f"{body}\n"
        )
        return AIGeneratedIngest(title=title, domain=domain, summary=summary, wiki_markdown=wiki_markdown)

    def ingest(
        self,
        vault_root: Path,
        parsed: ParsedIngestInput,
        generated: AIGeneratedIngest,
        merge_same_title_notes: bool = True,
        attachment_markdown: str = "",
    ) -> IngestResult:
        raw_dir = vault_root / "raw" / generated.domain
        wiki_dir = vault_root / "wiki" / generated.domain
        raw_dir.mkdir(parents=True, exist_ok=True)
        wiki_dir.mkdir(parents=True, exist_ok=True)

        base_name = slugify_filename(generated.title, "note")
        raw_path = self._next_available_path(raw_dir, base_name, ".md")
        preferred_wiki_path = wiki_dir / f"{base_name}.md"
        if merge_same_title_notes and preferred_wiki_path.exists():
            wiki_path = preferred_wiki_path
            action = "merged"
        else:
            wiki_path = self._next_available_path(wiki_dir, base_name, ".md")
            action = "created"

        raw_path.write_text(self._build_raw_content(parsed, generated), encoding="utf-8")
        wiki_path.write_text(
            self._build_wiki_content(
                generated=generated,
                raw_path=raw_path,
                wiki_path=wiki_path,
                action=action,
                attachment_markdown=attachment_markdown,
            ),
            encoding="utf-8",
        )

        self._update_index(vault_root=vault_root, wiki_path=wiki_path, title=generated.title, summary=generated.summary)
        self._append_log(
            vault_root=vault_root,
            title=generated.title,
            wiki_path=wiki_path,
            domain=generated.domain,
            action=action,
        )

        return IngestResult(
            vault_root=vault_root,
            raw_path=raw_path,
            wiki_path=wiki_path,
            title=generated.title,
            action=action,
            index_updated=True,
            log_updated=True,
        )

    def load_ai_config_text(self, vault_root: Path) -> str:
        config_path = vault_root / "AI_CONFIG.md"
        if not config_path.exists():
            return ""
        return config_path.read_text(encoding="utf-8")

    def _build_raw_content(self, parsed: ParsedIngestInput, generated: AIGeneratedIngest) -> str:
        today = today_str()
        return (
            "---\n"
            f"title: {generated.title}\n"
            "source: AstrBot\n"
            f"created: {today}\n"
            f"domain: {generated.domain}\n"
            "---\n\n"
            f"{parsed.body.strip()}\n"
        )

    def _build_wiki_content(
        self,
        generated: AIGeneratedIngest,
        raw_path: Path,
        wiki_path: Path,
        action: str,
        attachment_markdown: str = "",
    ) -> str:
        today = today_str()
        relative_source = self._relative_link(from_path=wiki_path, to_path=raw_path)
        if action == "merged" and wiki_path.exists():
            return self._merge_wiki_content(
                existing_text=wiki_path.read_text(encoding="utf-8"),
                generated=generated,
                relative_source=relative_source,
                today=today,
                attachment_markdown=attachment_markdown,
            )

        body = self._normalize_generated_markdown(generated)
        if attachment_markdown:
            body = f"{body}\n\n{attachment_markdown.strip()}"
        return (
            f"{body}\n\n"
            f"- Domain: {generated.domain}\n"
            f"- Updated: {today}\n\n"
            "## Sources\n\n"
            f"- [原始素材]({relative_source})\n"
        )

    def _update_index(self, vault_root: Path, wiki_path: Path, title: str, summary: str) -> None:
        index_path = vault_root / "wiki" / "index.md"
        content = index_path.read_text(encoding="utf-8") if index_path.exists() else "# Wiki Index\n\n"
        relative_wiki = wiki_path.relative_to(vault_root).as_posix()
        today = today_str()
        entry = f"- [{title}]({relative_wiki}) | {summary} | Updated: {today}"

        lines = content.splitlines()
        kept: list[str] = []
        for line in lines:
            if line.startswith("- [") and f"]({relative_wiki})" in line:
                continue
            kept.append(line)

        while kept and kept[-1] == "":
            kept.pop()
        kept.extend(["", entry, ""])
        index_path.write_text("\n".join(kept), encoding="utf-8")

    def _append_log(self, vault_root: Path, title: str, wiki_path: Path, domain: str, action: str) -> None:
        log_path = vault_root / "wiki" / "log.md"
        relative_wiki = wiki_path.relative_to(vault_root).as_posix()
        today = today_str()
        block = (
            f"\n## [{today}] ingest | {title}\n"
            f"- Domain: {domain}\n"
            f"- Action: {action}\n"
            f"- Wiki: {relative_wiki}\n"
        )
        with log_path.open("a", encoding="utf-8") as fh:
            fh.write(block)

    def _next_available_path(self, folder: Path, base_name: str, suffix: str) -> Path:
        candidate = folder / f"{base_name}{suffix}"
        if not candidate.exists():
            return candidate

        index = 2
        while True:
            candidate = folder / f"{base_name}-{index}{suffix}"
            if not candidate.exists():
                return candidate
            index += 1

    def _relative_link(self, from_path: Path, to_path: Path) -> str:
        return ospath.relpath(to_path, from_path.parent).replace("\\", "/")

    def _normalize_generated_markdown(self, generated: AIGeneratedIngest) -> str:
        body = generated.wiki_markdown.strip()
        if not body.startswith("# "):
            body = f"# {generated.title}\n\n{body}"
        return body

    def _merge_wiki_content(
        self,
        existing_text: str,
        generated: AIGeneratedIngest,
        relative_source: str,
        today: str,
        attachment_markdown: str = "",
    ) -> str:
        main_part, existing_sources = self._split_sources(existing_text)
        addition = self._strip_title(self._normalize_generated_markdown(generated), generated.title).strip()
        if attachment_markdown:
            addition = f"{addition}\n\n{attachment_markdown.strip()}"
        merged_body = main_part.rstrip()
        merged_body += f"\n\n## 补充收录 {today}\n\n{addition}\n"
        merged_body = re.sub(r"\n- Updated: .*$", f"\n- Updated: {today}", merged_body, count=1, flags=re.MULTILINE)

        sources = existing_sources[:]
        new_source = f"- [原始素材]({relative_source})"
        if new_source not in sources:
            sources.append(new_source)

        return f"{merged_body}\n\n## Sources\n\n" + "\n".join(sources) + "\n"

    def _split_sources(self, text: str) -> tuple[str, list[str]]:
        marker = "\n## Sources"
        if marker not in text:
            return text.rstrip(), []

        main_part, sources_part = text.split(marker, 1)
        source_lines = []
        for line in sources_part.splitlines():
            stripped = line.strip()
            if stripped.startswith("- ["):
                source_lines.append(stripped)
        return main_part.rstrip(), source_lines

    def _strip_title(self, text: str, title: str) -> str:
        first_line = f"# {title}"
        if text.startswith(first_line):
            return text[len(first_line):].lstrip()
        return text
