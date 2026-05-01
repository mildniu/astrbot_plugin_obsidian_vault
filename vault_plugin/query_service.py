from __future__ import annotations

from dataclasses import dataclass
from os import path as ospath
from pathlib import Path

from .text_utils import slugify_filename, summarize_text, today_str


@dataclass
class IndexEntry:
    title: str
    relative_path: str
    summary: str
    updated: str


@dataclass
class ParsedQueryInput:
    question: str


@dataclass
class QueryContext:
    question: str
    entries: list[IndexEntry]
    excerpts: list[str]


@dataclass
class ArchivedQueryResult:
    wiki_path: Path
    title: str


class QueryService:
    DEFAULT_ARCHIVE_DOMAIN = "归档问答"

    def parse_command_text(self, raw_input: str) -> ParsedQueryInput:
        text = raw_input.strip()
        if text.startswith("/wiki_query_archive"):
            text = text[len("/wiki_query_archive"):].strip()
        elif text.startswith("/收录查询"):
            text = text[len("/收录查询"):].strip()
        elif text.startswith("/收录搜索"):
            text = text[len("/收录搜索"):].strip()
        elif text.startswith("收录查询"):
            text = text[len("收录查询"):].strip()
        elif text.startswith("收录搜索"):
            text = text[len("收录搜索"):].strip()
        elif text.startswith("/wiki_query"):
            text = text[len("/wiki_query"):].strip()
        elif text.startswith("/wiki_search"):
            text = text[len("/wiki_search"):].strip()

        if not text:
            raise ValueError("请在指令后面提供问题，例如：/wiki_query 我关于项目管理记过什么")

        return ParsedQueryInput(question=text)

    def build_context(self, vault_root: Path, parsed: ParsedQueryInput, limit: int = 3) -> QueryContext:
        entries = self._read_index(vault_root=vault_root)
        ranked = self._rank_entries(entries=entries, question=parsed.question)[:limit]
        excerpts: list[str] = []
        for entry in ranked:
            wiki_path = vault_root / entry.relative_path
            if wiki_path.exists():
                excerpts.append(self._build_excerpt(entry=entry, wiki_path=wiki_path))

        return QueryContext(question=parsed.question, entries=ranked, excerpts=excerpts)

    def build_fallback_answer(self, context: QueryContext) -> str:
        if not context.entries:
            return "没有在当前 wiki 索引里找到明显相关的文章。"

        lines = ["先在当前 wiki 里找到这些相关内容：", ""]
        for entry in context.entries:
            lines.append(f"- {entry.title}（{entry.relative_path}）")
            if entry.summary:
                lines.append(f"  摘要：{entry.summary}")
        return "\n".join(lines)

    def build_llm_prompt(self, context: QueryContext) -> tuple[str, str]:
        if context.excerpts:
            references = "\n\n".join(context.excerpts)
        else:
            references = "当前没有找到候选文章。"

        system_prompt = (
            "你是一个本地知识库助手。优先根据给定 wiki 内容回答，不要编造未出现的结论。"
            "回答尽量简洁；如果引用文章，请写出相对路径。"
        )
        prompt = (
            f"用户问题：{context.question}\n\n"
            "以下是从本地 wiki 检索到的候选内容：\n"
            f"{references}\n\n"
            "请基于这些内容回答。如果信息不足，请明确说信息不足。"
        )
        return system_prompt, prompt

    def archive_answer(self, vault_root: Path, question: str, answer: str, domain: str | None = None) -> ArchivedQueryResult:
        archive_domain = domain or self.DEFAULT_ARCHIVE_DOMAIN
        wiki_dir = vault_root / "wiki" / archive_domain
        wiki_dir.mkdir(parents=True, exist_ok=True)

        title = summarize_text(question, limit=30).replace("...", "")
        base_name = slugify_filename(title, "archived-query")
        wiki_path = self._next_available_path(wiki_dir, base_name, ".md")
        today = today_str()

        content = (
            f"# {title}\n\n"
            f"- Archived: yes\n"
            f"- Updated: {today}\n\n"
            "## Question\n\n"
            f"{question}\n\n"
            "## Answer\n\n"
            f"{answer.strip()}\n"
        )
        wiki_path.write_text(content, encoding="utf-8")

        self._update_index(vault_root=vault_root, wiki_path=wiki_path, title=title, summary=summarize_text(answer), archived=True)
        self._append_log(vault_root=vault_root, title=title, wiki_path=wiki_path)
        return ArchivedQueryResult(wiki_path=wiki_path, title=title)

    def _read_index(self, vault_root: Path) -> list[IndexEntry]:
        index_path = vault_root / "wiki" / "index.md"
        if not index_path.exists():
            return []

        entries: list[IndexEntry] = []
        for line in index_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line.startswith("- [") or "](" not in line or ") | " not in line:
                continue

            title_start = 3
            title_end = line.find("](")
            path_start = title_end + 2
            path_end = line.find(")", path_start)
            rest = line[path_end + 1 :].strip()
            parts = [part.strip() for part in rest.split("|")]
            summary = parts[1] if len(parts) > 1 else ""
            updated = parts[2].replace("Updated:", "").strip() if len(parts) > 2 else ""
            entries.append(
                IndexEntry(
                    title=line[title_start:title_end],
                    relative_path=line[path_start:path_end],
                    summary=summary,
                    updated=updated,
                )
            )
        return entries

    def _rank_entries(self, entries: list[IndexEntry], question: str) -> list[IndexEntry]:
        keywords = self._extract_keywords(question)
        if not keywords:
            return entries

        def score(entry: IndexEntry) -> tuple[int, str]:
            text = f"{entry.title} {entry.summary}".lower()
            matched = sum(1 for word in keywords if word in text)
            whole = 1 if question.lower() in text else 0
            return (whole * 100 + matched, entry.updated)

        ranked = sorted(entries, key=score, reverse=True)
        matched = [entry for entry in ranked if score(entry)[0] > 0]
        return matched or ranked

    def _build_excerpt(self, entry: IndexEntry, wiki_path: Path) -> str:
        body = wiki_path.read_text(encoding="utf-8")
        compact = "\n".join(body.splitlines()[:20]).strip()
        return f"文章：{entry.title}\n路径：{entry.relative_path}\n内容：\n{compact}"

    def _update_index(self, vault_root: Path, wiki_path: Path, title: str, summary: str, archived: bool = False) -> None:
        index_path = vault_root / "wiki" / "index.md"
        content = index_path.read_text(encoding="utf-8") if index_path.exists() else "# Wiki Index\n\n"
        relative_wiki = wiki_path.relative_to(vault_root).as_posix()
        summary_text = f"[Archived] {summary}" if archived else summary
        today = today_str()
        entry = f"- [{title}]({relative_wiki}) | {summary_text} | Updated: {today}"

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

    def _append_log(self, vault_root: Path, title: str, wiki_path: Path) -> None:
        log_path = vault_root / "wiki" / "log.md"
        relative_wiki = wiki_path.relative_to(vault_root).as_posix()
        today = today_str()
        block = (
            f"\n## [{today}] query | Archived: {title}\n"
            f"- Wiki: {relative_wiki}\n"
        )
        with log_path.open("a", encoding="utf-8") as fh:
            fh.write(block)

    def _extract_keywords(self, question: str) -> list[str]:
        normalized = question.lower()
        for token in ["？", "?", "，", ",", "。", ".", "！", "!", "：", ":", "；", ";", "/", "\\", "|"]:
            normalized = normalized.replace(token, " ")

        stopwords = {
            "我",
            "我的",
            "关于",
            "有关",
            "什么",
            "有哪些",
            "有没有",
            "内容",
            "记录",
            "写过",
            "总结",
            "一下",
            "查一下",
            "吗",
            "呢",
            "里",
            "里面",
        }

        parts = [part.strip() for part in normalized.split() if part.strip()]
        keywords = [part for part in parts if part not in stopwords]
        if keywords:
            return keywords

        collapsed = normalized.replace(" ", "")
        return [collapsed] if collapsed else []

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
